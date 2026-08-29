"""NullReasoner deterministic explanation engine (§F.3).
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from cortex_v1.core.configuration import ExplanationConfig
from cortex_v1.presentation.contracts import (
    EpistemicLevel,
    EvidenceChip,
    Explanation,
    MissingReason,
    ReferenceResolution,
)
from cortex_v1.presentation.epistemics import (
    ConfidenceBand,
    PolicyContext,
    apply_policy,
    calculate_rubric_score,
    score_to_confidence_band,
)
from cortex_v1.presentation.explanation.correlation import (
    CorrelatableFact,
    correlate_facts,
)
from cortex_v1.presentation.explanation.facts import (
    RawFactCandidate,
    extract_facts,
)
from cortex_v1.presentation.explanation.missing import derive_missing_evidence
from cortex_v1.presentation.explanation.recurrence import evaluate_recurrence
from cortex_v1.presentation.explanation.scope import (
    EpisodeScope,
    ExplanationScope,
    validate_and_clamp_scope,
)

__all__ = ["NullReasonerEngine"]

_CORTEX_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def _infer_kind(ref_id: str) -> str:
    """Infer evidence kind from reference ID prefix."""
    if ref_id.startswith("obs-") or ref_id.startswith("obs_"):
        return "observation"
    if ref_id.startswith("det-") or ref_id.startswith("det_"):
        return "detection"
    if ref_id.startswith("ep-") or ref_id.startswith("ep_"):
        return "episode"
    return "event"




class NullReasonerEngine:
    """Deterministic, pure-functional assessment engine."""

    def __init__(self, config: ExplanationConfig) -> None:
        self._config = config

    def explain_candidates(
        self,
        *,
        scope: ExplanationScope,
        candidates: list[RawFactCandidate],
        earliest_retained_utc: datetime | None,
        latest_retained_utc: datetime | None,
        similar_count: int = 0,
        now_utc: datetime,
        episode_range_resolver: Callable[[str], tuple[datetime, datetime]] | None = None,
    ) -> Explanation:
        """Assemble deterministic Explanation from candidate facts and retention state."""
        # 1. Scope validation & clamping
        resolver = episode_range_resolver or (lambda ep_id: (now_utc - timedelta(minutes=15), now_utc))
        eff_from, eff_to, banner = validate_and_clamp_scope(
            scope,
            earliest_retained_utc=earliest_retained_utc,
            latest_retained_utc=latest_retained_utc,
            max_range_seconds=self._config.max_range_seconds,
            padding_seconds=self._config.context_padding_seconds,
            episode_range_resolver=resolver,
        )

        # 2. Extract facts of record
        facts, missing_attributions = extract_facts(candidates)

        # 3. Recurrence evaluation
        rec_template, rec_slots, rec_level = evaluate_recurrence(
            similar_count=similar_count,
            earliest_retained_utc=earliest_retained_utc,
            now_utc=now_utc,
            lookback_seconds=self._config.recurrence_lookback_seconds,
        )

        # 4. Correlations
        correlatable = [
            CorrelatableFact(
                claim=f,
                occurred_at_utc=c.occurred_at_utc,
                actor_pid=c.actor_pid,
                actor_start_time=c.actor_start_time,
                resource_id=c.resource_id,
            )
            for f, c in zip(facts, candidates, strict=False)
        ]
        correlations = correlate_facts(
            correlatable,
            min_score=self._config.min_correlation_score,
            max_correlations=self._config.max_correlations,
            recurrence_count=similar_count,
            window_adequate=rec_level != EpistemicLevel.INSUFFICIENT,
        )

        # 5. Missing evidence
        missing_evidence = derive_missing_evidence(
            missing_attribution_count=len(missing_attributions),
            coverage_partial=banner.partial,
            coverage_clamped=banner.clamped,
        )

        # 6. Evidence chips
        chips: list[EvidenceChip] = []
        for f in facts:
            for ref in f.evidence_refs:
                kind = _infer_kind(ref)
                chips.append(
                    EvidenceChip(
                        reference_id=ref,
                        kind=kind,
                        label_template_id=f.template_id,
                        label_slots=f.slots,
                        occurred_at_utc=None,
                        resolution=ReferenceResolution.RESOLVED,
                        unresolved_reason=None,
                    )
                )
        chips.sort(key=lambda c: (c.reference_id, c.kind))

        # 7. Epistemic outcome level and rubric score (§F.5)
        kinds = {c.kind for c in chips}
        ref_count = len(chips)
        kind_count = len(kinds)

        # Evidence breadth sub-score
        if ref_count >= 4 and kind_count >= 3:
            breadth_score = 3
        elif ref_count >= 3 and kind_count >= 2:
            breadth_score = 2
        elif ref_count >= 2:
            breadth_score = 1
        else:
            breadth_score = 0

        # Temporal tightness sub-score
        best_corr_score = max((c.score for c in correlations), default=0)
        if best_corr_score >= 10:
            temporal_score = 3
        elif best_corr_score >= 7:
            temporal_score = 2
        elif best_corr_score >= 4:
            temporal_score = 1
        else:
            temporal_score = 0

        # Recurrence sub-score
        if similar_count >= 3:
            rec_score = 3
        elif similar_count in (1, 2):
            rec_score = 2
        elif rec_level != EpistemicLevel.INSUFFICIENT:
            rec_score = 1
        else:
            rec_score = 0

        # Coverage completeness sub-score
        if banner.partial or banner.clamped:
            coverage_score = 1
        else:
            coverage_score = 3

        # Capability completeness sub-score
        unavail_caps = sum(
            1 for m in missing_evidence if m[1] == MissingReason.CAPABILITY_UNAVAILABLE
        )
        if unavail_caps == 0:
            cap_score = 3
        elif unavail_caps == 1:
            cap_score = 1
        else:
            cap_score = 0

        rubric_score = calculate_rubric_score(
            evidence_breadth=breadth_score,
            temporal_tightness=temporal_score,
            recurrence=rec_score,
            coverage_completeness=coverage_score,
            capability_completeness=cap_score,
        )
        confidence_band = score_to_confidence_band(rubric_score)

        if len(correlations) > 0:
            outcome_level = EpistemicLevel.CORRELATED
        elif len(facts) > 0 and len(missing_attributions) == 0:
            outcome_level = EpistemicLevel.OBSERVED
        else:
            outcome_level = EpistemicLevel.INSUFFICIENT
            confidence_band = ConfidenceBand.NONE

        # Deterministic explanation ID
        scope_kind = "episode" if isinstance(scope, EpisodeScope) else "range"
        from_str = eff_from.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        to_str = eff_to.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        raw_key = f"explanation:{scope_kind}:{from_str}:{to_str}:{len(facts)}:{len(correlations)}"
        exp_uuid = uuid.uuid5(_CORTEX_NAMESPACE, raw_key)
        explanation_id = f"exp-{exp_uuid.hex[:12]}"

        candidate_explanation = Explanation(
            explanation_id=explanation_id,
            engine_id="null_reasoner",
            engine_version="1",
            scope_kind=scope_kind,
            scope_from_utc=eff_from,
            scope_to_utc=eff_to,
            outcome_level=outcome_level,
            confidence=confidence_band.value,
            confidence_score=rubric_score,
            confidence_caps_applied=(),
            facts=facts,
            correlations=correlations,
            recurrence_template_id=rec_template.value,
            recurrence_slots=rec_slots,
            missing_evidence=missing_evidence,
            chips=tuple(chips),
            coverage=banner,
            generated_from_now_utc=now_utc,
        )

        # 8. Apply Policy with Hard Caps and Downgrade-Only Invariant
        policy_context = PolicyContext(
            has_unattributed_core_fact=len(missing_attributions) > 0,
            has_unavailable_capability=unavail_caps > 0,
            is_coverage_partial_or_clamped=banner.partial or banner.clamped,
            evidence_kinds_count=len(kinds) if kinds else 0,
            has_stated_alternatives=False,
            is_recurrence_unknown=rec_level == EpistemicLevel.INSUFFICIENT,
        )

        return apply_policy(candidate_explanation, policy_context)


