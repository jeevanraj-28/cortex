"""Evidence package builder and canonical ordering pipeline (§F.1, §F.2, §F.3).

TRUST: Contains quoted observation data; every untrusted value is wrapped in quoted_data.
"""
from __future__ import annotations

import hashlib
from typing import Any

from cortex_v1.core.clock import Clock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import IdGenerator
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.presentation.sanitize import quoted_data
from cortex_v1.reasoning.contracts import (
    PACKAGE_SCHEMA_VERSION,
    EvidenceBudgetExceeded,
    EvidenceBundle,
    EvidenceGap,
    EvidenceIndexEntry,
    EvidenceItem,
    EvidenceKind,
    EvidencePackage,
    GapKind,
    PackageQuality,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
)

__all__ = [
    "build_evidence_package",
]

_KIND_ORDER: dict[EvidenceKind, int] = {
    EvidenceKind.OBSERVED_METRIC: 0,
    EvidenceKind.OBSERVED_PROCESS: 1,
    EvidenceKind.EVENT: 2,
    EvidenceKind.DETECTION: 3,
    EvidenceKind.EPISODE: 4,
    EvidenceKind.CORRELATION: 5,
    EvidenceKind.RECURRENCE: 6,
    EvidenceKind.CONTEXT: 7,
    EvidenceKind.CONTRARY: 8,
}

_GAP_ORDER: dict[GapKind, int] = {
    GapKind.NOT_RETAINED: 0,
    GapKind.CAPABILITY_UNAVAILABLE: 1,
    GapKind.CAPABILITY_NOT_SUPPORTED: 2,
    GapKind.OBSERVATION_DEGRADED: 3,
    GapKind.OBSERVATION_TIMEOUT: 4,
    GapKind.WINDOW_TRUNCATED: 5,
    GapKind.ITEM_BUDGET_TRUNCATED: 6,
    GapKind.UNRESOLVED_REFERENCE: 7,
    GapKind.RECURRENCE_UNANSWERABLE: 8,
    GapKind.NO_CONTRARY_EVIDENCE_FOUND: 9,
}


def _item_sort_key(cand: RawEvidenceCandidate) -> tuple[int, str, str, str, str]:
    return (
        _KIND_ORDER.get(cand.kind, 99),
        cand.occurred_at_utc or "",
        cand.template_id,
        canonical_json(cand.slots),
        cand.source_refs[0] if cand.source_refs else "",
    )


def _gap_sort_key(gap: RawGapCandidate) -> tuple[int, str, str]:
    return (
        _GAP_ORDER.get(gap.gap_kind, 99),
        gap.subject,
        gap.template_id,
    )


def build_evidence_package(
    bundle: EvidenceBundle,
    *,
    question_kind: QuestionKind,
    config: ReasoningConfig,
    clock: Clock,
    id_generator: IdGenerator,
) -> EvidencePackage:
    """Build a deterministic, bounded, canonical EvidencePackage from an EvidenceBundle."""
    # 1. Quoting and sanitization of slot values
    sanitized_items: list[RawEvidenceCandidate] = []
    for cand in bundle.items:
        quoted_slots = {
            k: quoted_data(v, max_cells=config.max_field_chars)
            for k, v in cand.slots.items()
        }
        sanitized_items.append(
            RawEvidenceCandidate(
                kind=cand.kind,
                template_id=cand.template_id,
                slots=quoted_slots,
                occurred_at_utc=cand.occurred_at_utc,
                source_refs=cand.source_refs,
                resolution_ok=cand.resolution_ok,
                capability_status=cand.capability_status,
                store_kind=cand.store_kind,
                store_id=cand.store_id,
            )
        )

    sanitized_contrary: list[RawEvidenceCandidate] = []
    for cand in bundle.contrary_items:
        quoted_slots = {
            k: quoted_data(v, max_cells=config.max_field_chars)
            for k, v in cand.slots.items()
        }
        sanitized_contrary.append(
            RawEvidenceCandidate(
                kind=cand.kind,
                template_id=cand.template_id,
                slots=quoted_slots,
                occurred_at_utc=cand.occurred_at_utc,
                source_refs=cand.source_refs,
                resolution_ok=cand.resolution_ok,
                capability_status=cand.capability_status,
                store_kind=cand.store_kind,
                store_id=cand.store_id,
            )
        )

    # 2. Canonical sorting
    sorted_items = sorted(sanitized_items, key=_item_sort_key)
    sorted_contrary = sorted(sanitized_contrary, key=_item_sort_key)

    # 3. Item budget truncation
    truncated_item_count = 0
    raw_gaps = list(bundle.gaps)

    if len(sorted_items) > config.max_items:
        truncated_item_count = len(sorted_items) - config.max_items
        sorted_items = sorted_items[: config.max_items]
        raw_gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.ITEM_BUDGET_TRUNCATED,
                subject=f"{truncated_item_count} items dropped",
                template_id="GAP_ITEM_BUDGET_TRUNCATED",
                slots={"count": str(truncated_item_count)},
            )
        )

    # Ensure len(gaps) >= 1
    if not raw_gaps:
        raw_gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                subject="window",
                template_id="GAP_NO_CONTRARY",
                slots={},
            )
        )

    # 4. Ordinal ID assignment
    final_items: list[EvidenceItem] = []
    final_contrary: list[EvidenceItem] = []
    final_index: list[EvidenceIndexEntry] = []

    ordinal = 1
    for cand in sorted_items:
        if ordinal > 9999:
            raise ValueError("Exceeded maximum 9999 evidence items in evidence package")
        ev_id = f"ev-{ordinal:04d}"
        final_items.append(
            EvidenceItem(
                evidence_id=ev_id,
                kind=cand.kind,
                template_id=cand.template_id,
                slots=cand.slots,
                occurred_at_utc=cand.occurred_at_utc,
                source_refs=cand.source_refs,
                resolution_ok=cand.resolution_ok,
                capability_status=cand.capability_status,
            )
        )
        final_index.append(
            EvidenceIndexEntry(
                evidence_id=ev_id,
                store_kind=cand.store_kind,
                store_id=cand.store_id,
                resolved=cand.resolution_ok,
            )
        )
        ordinal += 1

    for cand in sorted_contrary:
        if ordinal > 9999:
            raise ValueError("Exceeded maximum 9999 evidence items in evidence package")
        ev_id = f"ev-{ordinal:04d}"
        final_contrary.append(
            EvidenceItem(
                evidence_id=ev_id,
                kind=cand.kind,
                template_id=cand.template_id,
                slots=cand.slots,
                occurred_at_utc=cand.occurred_at_utc,
                source_refs=cand.source_refs,
                resolution_ok=cand.resolution_ok,
                capability_status=cand.capability_status,
            )
        )
        final_index.append(
            EvidenceIndexEntry(
                evidence_id=ev_id,
                store_kind=cand.store_kind,
                store_id=cand.store_id,
                resolved=cand.resolution_ok,
            )
        )
        ordinal += 1

    # 5. Gap sorting and ordinal IDs
    sorted_gaps = sorted(raw_gaps, key=_gap_sort_key)
    final_gaps: list[EvidenceGap] = []
    gap_ordinal = 1
    for raw_gap in sorted_gaps:
        if gap_ordinal > 9999:
            raise ValueError("Exceeded maximum 9999 gaps in evidence package")
        gap_id = f"gap-{gap_ordinal:04d}"
        final_gaps.append(
            EvidenceGap(
                gap_id=gap_id,
                gap_kind=raw_gap.gap_kind,
                subject=raw_gap.subject,
                template_id=raw_gap.template_id,
                slots={k: quoted_data(v) for k, v in raw_gap.slots.items()},
            )
        )
        gap_ordinal += 1

    # 6. Quality metrics
    all_final_items = final_items + final_contrary
    distinct_sources = {ref for it in all_final_items for ref in it.source_refs}
    distinct_kinds = {it.kind for it in all_final_items}
    unresolved_count = sum(1 for it in all_final_items if not it.resolution_ok)

    quality = PackageQuality(
        item_count=len(all_final_items),
        kind_count=len(distinct_kinds),
        distinct_source_count=len(distinct_sources),
        max_correlation_score=bundle.max_correlation_score,
        recurrence_seen_count=bundle.recurrence_seen_count,
        unresolved_reference_count=unresolved_count,
        gap_count=len(final_gaps),
        coverage_permille=bundle.coverage_permille,
    )

    built_from_now_utc = format_utc(clock.now_utc())

    # 7. Serialize package without fingerprint to compute character budget and sha256
    package_id = f"pkg-{hashlib.sha256((bundle.window_start_utc + bundle.window_end_utc + built_from_now_utc).encode('utf-8')).hexdigest()[:16]}"

    proto_dict: dict[str, Any] = {
        "package_id": package_id,
        "package_schema_version": PACKAGE_SCHEMA_VERSION,
        "question_kind": question_kind.value,
        "window_start_utc": bundle.window_start_utc,
        "window_end_utc": bundle.window_end_utc,
        "built_from_now_utc": built_from_now_utc,
        "items": [
            {
                "evidence_id": it.evidence_id,
                "kind": it.kind.value,
                "template_id": it.template_id,
                "slots": it.slots,
                "occurred_at_utc": it.occurred_at_utc,
                "source_refs": list(it.source_refs),
                "resolution_ok": it.resolution_ok,
                "capability_status": it.capability_status,
            }
            for it in final_items
        ],
        "contrary_items": [
            {
                "evidence_id": it.evidence_id,
                "kind": it.kind.value,
                "template_id": it.template_id,
                "slots": it.slots,
                "occurred_at_utc": it.occurred_at_utc,
                "source_refs": list(it.source_refs),
                "resolution_ok": it.resolution_ok,
                "capability_status": it.capability_status,
            }
            for it in final_contrary
        ],
        "gaps": [
            {
                "gap_id": g.gap_id,
                "gap_kind": g.gap_kind.value,
                "subject": g.subject,
                "template_id": g.template_id,
                "slots": g.slots,
            }
            for g in final_gaps
        ],
        "index": [
            {
                "evidence_id": entry.evidence_id,
                "store_kind": entry.store_kind,
                "store_id": entry.store_id,
                "resolved": entry.resolved,
            }
            for entry in final_index
        ],
        "quality": {
            "item_count": quality.item_count,
            "kind_count": quality.kind_count,
            "distinct_source_count": quality.distinct_source_count,
            "max_correlation_score": quality.max_correlation_score,
            "recurrence_seen_count": quality.recurrence_seen_count,
            "unresolved_reference_count": quality.unresolved_reference_count,
            "gap_count": quality.gap_count,
            "coverage_permille": quality.coverage_permille,
        },
        "allowed_vocabulary": list(bundle.allowed_vocabulary),
        "response_schema_fingerprint": bundle.response_schema_fingerprint,
        "truncated_item_count": truncated_item_count,
        "truncated_char_count": 0,
    }

    serialized_json = canonical_json(proto_dict)
    serialized_chars = len(serialized_json)

    if serialized_chars > config.max_package_chars:
        raise EvidenceBudgetExceeded(
            f"Evidence package character size ({serialized_chars}) exceeds max_package_chars budget ({config.max_package_chars})"
        )

    fingerprint = hashlib.sha256(serialized_json.encode("utf-8")).hexdigest()

    return EvidencePackage(
        package_id=package_id,
        package_schema_version=PACKAGE_SCHEMA_VERSION,
        question_kind=question_kind,
        window_start_utc=bundle.window_start_utc,
        window_end_utc=bundle.window_end_utc,
        built_from_now_utc=built_from_now_utc,
        items=tuple(final_items),
        contrary_items=tuple(final_contrary),
        gaps=tuple(final_gaps),
        index=tuple(final_index),
        quality=quality,
        allowed_vocabulary=bundle.allowed_vocabulary,
        response_schema_fingerprint=bundle.response_schema_fingerprint,
        serialized_chars=serialized_chars,
        truncated_item_count=truncated_item_count,
        truncated_char_count=0,
        fingerprint=fingerprint,
    )
