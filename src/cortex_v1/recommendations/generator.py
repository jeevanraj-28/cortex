"""Deterministic recommendation generator (§F.10).

TRUST: Generator signature consumes EvidencePackage only; completely isolated from model output.
Zero model involvement by construction.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Mapping

from cortex_v1.core.configuration import RecommendationsConfig
from cortex_v1.presentation.templates import render_template
from cortex_v1.reasoning.contracts import (
    EvidencePackage,
    GapKind,
)
from cortex_v1.recommendations.catalogue import RECOMMENDATION_CATALOGUE
from cortex_v1.recommendations.contracts import (
    Recommendation,
    RiskTier,
)
from cortex_v1.recommendations.predicates import evaluate_predicate

__all__ = [
    "generate_recommendations",
]

_CONFIDENCE_BAND_ORDER: Mapping[str, int] = {
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
}

_RISK_TIER_ORDER: Mapping[RiskTier, int] = {
    RiskTier.INVESTIGATE: 0,
    RiskTier.SAFE_DIAGNOSTIC: 1,
}


def _compute_package_band(package: EvidencePackage) -> str:
    """Compute deterministic confidence band directly from EvidencePackage metrics."""
    if package.quality.item_count == 0:
        return "none"
    if (
        package.quality.max_correlation_score >= 10
        and package.quality.recurrence_seen_count is not None
        and package.quality.recurrence_seen_count >= 3
    ):
        return "high"
    if package.quality.max_correlation_score >= 5 or package.quality.kind_count >= 2:
        return "medium"
    if package.quality.item_count >= 1:
        return "low"
    return "none"


def _parse_utc_iso(ts_str: str) -> datetime:
    """Parse ISO8601 UTC timestamp safely."""
    clean = ts_str.replace("Z", "+00:00")
    dt = datetime.fromisoformat(clean)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def generate_recommendations(
    package: EvidencePackage,
    *,
    config: RecommendationsConfig | None = None,
    now_utc: datetime | None = None,
    include_stale: bool = False,
) -> tuple[Recommendation, ...]:
    """Produce deterministic recommendations from an EvidencePackage with zero model involvement.

    Selection Algorithm (§F.10):
    1. For every catalogue entry, evaluate all predicate_ids against the package. All must be True.
    2. Drop entries whose prerequisite_capabilities have a CAPABILITY_UNAVAILABLE or
       CAPABILITY_NOT_SUPPORTED gap.
    3. Drop entries whose min_confidence_band exceeds the package's deterministic band.
    4. Weak-evidence rule: when package band is 'low' or 'none', only INVESTIGATE entries are selected.
    5. Mark stale (and exclude from default view unless include_stale=True) any entry whose
       supporting evidence is older than staleness_seconds.
    6. Sort by (risk_tier_order, -evidence_strength, recommendation_id.value) — total order.
    7. Truncate to config.max_results.
    """
    cfg = config or RecommendationsConfig()
    if not cfg.enabled:
        return ()

    package_band = _compute_package_band(package)
    package_band_val = _CONFIDENCE_BAND_ORDER.get(package_band, 0)

    # Pre-index package timestamps for staleness evaluation
    item_timestamps: dict[str, datetime] = {}
    for item in package.items:
        if item.occurred_at_utc is not None:
            try:
                item_timestamps[item.evidence_id] = _parse_utc_iso(item.occurred_at_utc)
            except Exception:
                pass


    # Index unavailable capabilities
    unavailable_caps = {
        gap.subject
        for gap in package.gaps
        if gap.gap_kind in (GapKind.CAPABILITY_UNAVAILABLE, GapKind.CAPABILITY_NOT_SUPPORTED)
        and gap.subject
    }

    candidates: list[Recommendation] = []

    for entry in RECOMMENDATION_CATALOGUE:
        # 1. Predicates check
        all_matched = True
        combined_ev_ids: list[str] = []
        combined_slots: dict[str, str] = {}

        for pred_id in entry.predicate_ids:
            matched, ev_ids, slots = evaluate_predicate(pred_id, package)
            if not matched or not ev_ids:
                all_matched = False
                break
            for ev_id in ev_ids:
                if ev_id not in combined_ev_ids:
                    combined_ev_ids.append(ev_id)
            combined_slots.update(slots)

        if not all_matched or not combined_ev_ids:
            continue

        # 2. Prerequisite capabilities check
        if any(cap in unavailable_caps for cap in entry.prerequisite_capabilities):
            continue

        # 3. Min confidence band check
        min_band_val = _CONFIDENCE_BAND_ORDER.get(entry.min_confidence_band, 0)
        if package_band_val < min_band_val:
            continue

        # 4. Weak-evidence rule: only INVESTIGATE on low/none band
        if package_band in ("none", "low") and entry.risk_tier != RiskTier.INVESTIGATE:
            continue

        # 5. Staleness check
        is_stale = False
        stale_reason: str | None = None
        if now_utc is not None and combined_ev_ids:
            ts_list = [item_timestamps[eid] for eid in combined_ev_ids if eid in item_timestamps]
            if ts_list:
                latest_ev_time = max(ts_list)
                age_seconds = (now_utc - latest_ev_time).total_seconds()
                if age_seconds > entry.staleness_seconds:
                    is_stale = True
                    stale_reason = (
                        f"supporting evidence is {int(age_seconds)}s old "
                        f"(exceeds {entry.staleness_seconds}s staleness threshold)"
                    )

        if is_stale and not include_stale:
            continue

        # 6. Render headline
        headline = render_template(entry.template_id, combined_slots)
        rationale = (
            f"Deterministic next step derived from {len(combined_ev_ids)} "
            f"evidence item(s) in package ({package_band} confidence band)."
        )

        rec = Recommendation(
            recommendation_id=entry.recommendation_id,
            template_id=entry.template_id,
            risk_tier=entry.risk_tier,
            reversibility=entry.reversibility,
            headline=headline,
            rationale=rationale,
            slots=combined_slots,
            evidence_ids=tuple(combined_ev_ids),
            confidence_band=package_band,
            stale=is_stale,
            stale_reason=stale_reason,
        )
        candidates.append(rec)

    # 7. Total deterministic sorting
    candidates.sort(
        key=lambda r: (
            _RISK_TIER_ORDER.get(r.risk_tier, 0),
            -len(r.evidence_ids),
            r.recommendation_id.value,
        )
    )

    # 8. Truncation
    max_count = max(1, cfg.max_results)
    return tuple(candidates[:max_count])
