"""Deterministic evidence predicates for recommendation matching (§F.10).

TRUST: Fully trusted deterministic rules operating directly on EvidencePackage data.
"""
from __future__ import annotations

from typing import Callable

from cortex_v1.reasoning.contracts import (
    EvidenceKind,
    EvidencePackage,
    GapKind,
)

__all__ = [
    "EvidencePredicate",
    "PREDICATE_REGISTRY",
    "evaluate_predicate",
]

# (matched, evidence_ids, extracted_slots)
PredicateResult = tuple[bool, tuple[str, ...], dict[str, str]]
EvidencePredicate = Callable[[EvidencePackage], PredicateResult]


def pred_has_co_occurring_process(package: EvidencePackage) -> PredicateResult:
    """Matches if an observed process is present in the package."""
    for item in package.items:
        if item.kind == EvidenceKind.OBSERVED_PROCESS or "process_name" in item.slots:
            pname = item.slots.get("process_name") or f"pid {item.slots.get('pid', 'unknown')}"
            return True, (item.evidence_id,), {"process_name": pname}
    return False, (), {}


def pred_has_disk_pressure(package: EvidencePackage) -> PredicateResult:
    """Matches if disk activity or pressure is recorded."""
    for item in package.items:
        if (
            item.kind == EvidenceKind.OBSERVED_METRIC
            and (item.slots.get("metric") == "disk" or "disk" in item.template_id.lower())
        ):
            return (
                True,
                (item.evidence_id,),
                {"window_start": package.window_start_utc, "window_end": package.window_end_utc},
            )
    return False, (), {}


def pred_has_new_service(package: EvidencePackage) -> PredicateResult:
    """Matches if a new service or service event was recorded."""
    for item in package.items:
        if item.kind == EvidenceKind.EVENT and (
            "service" in item.template_id.lower() or "service_name" in item.slots
        ):
            sname = item.slots.get("service_name", "new_service")
            return True, (item.evidence_id,), {"service_name": sname}
    return False, (), {}


def pred_has_recurrence(package: EvidencePackage) -> PredicateResult:
    """Matches if recurring episodes were observed."""
    if package.quality.recurrence_seen_count is not None and package.quality.recurrence_seen_count >= 1:
        count = package.quality.recurrence_seen_count
        first_ev = package.items[0].evidence_id if package.items else (package.gaps[0].gap_id if package.gaps else "ev-0001")
        return True, (first_ev,), {"count": str(count)}
    for item in package.items:
        if item.kind == EvidenceKind.RECURRENCE:
            count_str = item.slots.get("count", "1")
            return True, (item.evidence_id,), {"count": count_str}
    return False, (), {}


def pred_has_correlated_anomaly(package: EvidencePackage) -> PredicateResult:
    """Matches multi-kind correlated anomaly candidates."""
    if (
        package.quality.max_correlation_score >= 5
        or package.quality.kind_count >= 2
        or any(item.kind == EvidenceKind.CORRELATION for item in package.items)
    ):
        ev_ids = tuple(item.evidence_id for item in package.items[:3]) or (
            (package.gaps[0].gap_id,) if package.gaps else ("ev-0001",)
        )
        return (
            True,
            ev_ids,
            {"window_start": package.window_start_utc, "window_end": package.window_end_utc},
        )
    return False, (), {}


def pred_has_capability_gap(package: EvidencePackage) -> PredicateResult:
    """Matches if an observation capability was unavailable."""
    for gap in package.gaps:
        if gap.gap_kind in (GapKind.CAPABILITY_UNAVAILABLE, GapKind.CAPABILITY_NOT_SUPPORTED):
            cap_name = gap.subject or gap.slots.get("capability", "unspecified")
            return True, (gap.gap_id,), {"capability": cap_name}
    return False, (), {}


def pred_has_retention_gap(package: EvidencePackage) -> PredicateResult:
    """Matches if records were pruned outside retention."""
    for gap in package.gaps:
        if gap.gap_kind == GapKind.NOT_RETAINED:
            earliest = gap.slots.get("earliest_utc", package.window_start_utc)
            return True, (gap.gap_id,), {"earliest_utc": earliest}
    return False, (), {}


def pred_has_truncated_or_sparse_window(package: EvidencePackage) -> PredicateResult:
    """Matches if the window is truncated, budget-capped, or sparse."""
    for gap in package.gaps:
        if gap.gap_kind in (
            GapKind.WINDOW_TRUNCATED,
            GapKind.ITEM_BUDGET_TRUNCATED,
            GapKind.OBSERVATION_TIMEOUT,
            GapKind.RECURRENCE_UNANSWERABLE,
        ):
            return True, (gap.gap_id,), {}
    if package.quality.item_count == 0 and len(package.gaps) >= 1:
        return True, (package.gaps[0].gap_id,), {}
    return False, (), {}


PREDICATE_REGISTRY: dict[str, EvidencePredicate] = {
    "has_co_occurring_process": pred_has_co_occurring_process,
    "has_disk_pressure": pred_has_disk_pressure,
    "has_new_service": pred_has_new_service,
    "has_recurrence": pred_has_recurrence,
    "has_correlated_anomaly": pred_has_correlated_anomaly,
    "has_capability_gap": pred_has_capability_gap,
    "has_retention_gap": pred_has_retention_gap,
    "has_truncated_or_sparse_window": pred_has_truncated_or_sparse_window,
}


def evaluate_predicate(predicate_id: str, package: EvidencePackage) -> PredicateResult:
    """Evaluate a registered predicate against an EvidencePackage."""
    if predicate_id not in PREDICATE_REGISTRY:
        raise ValueError(f"Unknown predicate_id: '{predicate_id}'")
    return PREDICATE_REGISTRY[predicate_id](package)
