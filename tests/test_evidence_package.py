"""Tests for Evidence Package contracts, ordinal ID assignment, and deterministic bounded builder (P5.1).
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.reasoning.contracts import (
    EvidenceBudgetExceeded,
    EvidenceBundle,
    EvidenceKind,
    GapKind,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
)
from cortex_v1.reasoning.evidence import build_evidence_package


def _make_candidate(
    kind: EvidenceKind,
    occurred_at_utc: str = "2026-08-28T10:00:00.000000Z",
    template_id: str = "E_TEST",
    slots: dict[str, str] | None = None,
    source_refs: tuple[str, ...] = ("ref-1",),
    resolution_ok: bool = True,
    capability_status: str = "AVAILABLE",
    store_kind: str = "event",
    store_id: str = "evt-12345",
) -> RawEvidenceCandidate:
    return RawEvidenceCandidate(
        kind=kind,
        template_id=template_id,
        slots=slots or {"msg": "test event"},
        occurred_at_utc=occurred_at_utc,
        source_refs=source_refs,
        resolution_ok=resolution_ok,
        capability_status=capability_status,
        store_kind=store_kind,
        store_id=store_id,
    )


def test_evidence_package_canonical_ordering_and_ordinal_ids() -> None:
    """Ordinal IDs are assigned sequentially in canonical order (ev-0001..) and are stable."""
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    id_gen = SequentialIdGenerator()
    config = ReasoningConfig()

    cand1 = _make_candidate(
        kind=EvidenceKind.EVENT,
        occurred_at_utc="2026-08-28T10:05:00.000000Z",
        store_id="evt-2",
    )
    cand2 = _make_candidate(
        kind=EvidenceKind.OBSERVED_METRIC,
        occurred_at_utc="2026-08-28T10:01:00.000000Z",
        store_id="obs-1",
    )
    cand3 = _make_candidate(
        kind=EvidenceKind.DETECTION,
        occurred_at_utc="2026-08-28T10:02:00.000000Z",
        store_id="det-1",
    )

    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(cand1, cand2, cand3),
        gaps=(RawGapCandidate(gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND, subject="system", template_id="GAP_NONE", slots={}),),
    )

    pkg1 = build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=config,
        clock=clock,
        id_generator=id_gen,
    )

    # Kind order: OBSERVED_METRIC (0), EVENT (2), DETECTION (3)
    assert len(pkg1.items) == 3
    assert pkg1.items[0].evidence_id == "ev-0001"
    assert pkg1.items[0].kind == EvidenceKind.OBSERVED_METRIC
    assert pkg1.items[1].evidence_id == "ev-0002"
    assert pkg1.items[1].kind == EvidenceKind.EVENT
    assert pkg1.items[2].evidence_id == "ev-0003"
    assert pkg1.items[2].kind == EvidenceKind.DETECTION

    # Build second time: must be byte-identical and fingerprint identical
    id_gen2 = SequentialIdGenerator()
    pkg2 = build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=config,
        clock=clock,
        id_generator=id_gen2,
    )
    assert pkg1.fingerprint == pkg2.fingerprint


def test_evidence_package_fingerprint_changes_on_any_field_change() -> None:
    """Fingerprint changes when any item or field in the package changes."""
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    id_gen = SequentialIdGenerator()
    config = ReasoningConfig()

    bundle1 = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(_make_candidate(kind=EvidenceKind.EVENT, slots={"msg": "alpha"}),),
        gaps=(RawGapCandidate(gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND, subject="sys", template_id="GAP_NONE", slots={}),),
    )
    bundle2 = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(_make_candidate(kind=EvidenceKind.EVENT, slots={"msg": "beta"}),),
        gaps=(RawGapCandidate(gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND, subject="sys", template_id="GAP_NONE", slots={}),),
    )

    pkg1 = build_evidence_package(bundle1, question_kind=QuestionKind.WHY_SLOW_NOW, config=config, clock=clock, id_generator=id_gen)
    pkg2 = build_evidence_package(bundle2, question_kind=QuestionKind.WHY_SLOW_NOW, config=config, clock=clock, id_generator=id_gen)

    assert pkg1.fingerprint != pkg2.fingerprint


def test_evidence_package_mandatory_gaps_and_capability_gap_handling() -> None:
    """len(gaps) >= 1 always, and capability gaps are preserved and never fabricated as zeros."""
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    id_gen = SequentialIdGenerator()
    config = ReasoningConfig()

    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(),
        gaps=(RawGapCandidate(gap_kind=GapKind.CAPABILITY_UNAVAILABLE, subject="network_flow", template_id="GAP_CAP_UNAVAIL", slots={"cap": "network_flow"}),),
    )

    pkg = build_evidence_package(bundle, question_kind=QuestionKind.WHAT_CHANGED, config=config, clock=clock, id_generator=id_gen)

    assert len(pkg.gaps) >= 1
    assert pkg.gaps[0].gap_id == "gap-0001"
    assert pkg.gaps[0].gap_kind == GapKind.CAPABILITY_UNAVAILABLE
    assert pkg.gaps[0].subject == "network_flow"
    assert pkg.quality.gap_count == 1
    assert pkg.quality.item_count == 0


def test_evidence_package_budget_exceeded_raises() -> None:
    """Exceeding max_package_chars raises EvidenceBudgetExceeded and never silently truncates."""
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    id_gen = SequentialIdGenerator()
    # Set a very tiny character cap
    config = ReasoningConfig(max_package_chars=100)

    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(_make_candidate(kind=EvidenceKind.EVENT, slots={"msg": "long text exceeding budget " * 10}),),
        gaps=(RawGapCandidate(gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND, subject="sys", template_id="GAP_NONE", slots={}),),
    )

    with pytest.raises(EvidenceBudgetExceeded) as exc_info:
        build_evidence_package(bundle, question_kind=QuestionKind.WHY_SLOW_NOW, config=config, clock=clock, id_generator=id_gen)

    assert "budget" in str(exc_info.value).lower()


def test_evidence_package_item_truncation_accounting() -> None:
    """Exceeding max_items truncates in canonical order and sets truncated_item_count exactly."""
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    id_gen = SequentialIdGenerator()
    config = ReasoningConfig(max_items=2)

    items = tuple(
        _make_candidate(kind=EvidenceKind.EVENT, occurred_at_utc=f"2026-08-28T10:0{i}:00.000000Z", store_id=f"evt-{i}")
        for i in range(5)
    )
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=items,
        gaps=(RawGapCandidate(gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND, subject="sys", template_id="GAP_NONE", slots={}),),
    )

    pkg = build_evidence_package(bundle, question_kind=QuestionKind.WHY_SLOW_NOW, config=config, clock=clock, id_generator=id_gen)

    assert len(pkg.items) == 2
    assert pkg.truncated_item_count == 3
    # Check that an ITEM_BUDGET_TRUNCATED gap was added
    gap_kinds = [g.gap_kind for g in pkg.gaps]
    assert GapKind.ITEM_BUDGET_TRUNCATED in gap_kinds


def test_evidence_package_untrusted_string_quoting() -> None:
    """Every untrusted string in item slots is wrapped in quoted_data format."""
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    id_gen = SequentialIdGenerator()
    config = ReasoningConfig()

    raw_command = "python -c 'print(\"hello\"); import os'"
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(_make_candidate(kind=EvidenceKind.EVENT, slots={"cmd": raw_command}),),
        gaps=(RawGapCandidate(gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND, subject="sys", template_id="GAP_NONE", slots={}),),
    )

    pkg = build_evidence_package(bundle, question_kind=QuestionKind.WHY_SLOW_NOW, config=config, clock=clock, id_generator=id_gen)

    slot_val = pkg.items[0].slots["cmd"]
    assert slot_val.startswith('"') and slot_val.endswith('"')
    assert "hello" in slot_val


def test_evidence_package_index_integrity() -> None:
    """Index maps every ordinal ID to real store ID with no orphans or missing mappings."""
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    id_gen = SequentialIdGenerator()
    config = ReasoningConfig()

    cand1 = _make_candidate(kind=EvidenceKind.EVENT, store_id="evt-real-123")
    cand2 = _make_candidate(kind=EvidenceKind.OBSERVED_PROCESS, store_id="proc-real-456")

    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(cand1, cand2),
        gaps=(RawGapCandidate(gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND, subject="sys", template_id="GAP_NONE", slots={}),),
    )

    pkg = build_evidence_package(bundle, question_kind=QuestionKind.WHY_SLOW_NOW, config=config, clock=clock, id_generator=id_gen)

    assert len(pkg.index) == 2
    index_map = {entry.evidence_id: entry.store_id for entry in pkg.index}
    assert index_map["ev-0001"] == "proc-real-456"  # OBSERVED_PROCESS sorts before EVENT
    assert index_map["ev-0002"] == "evt-real-123"
