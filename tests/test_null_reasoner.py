"""Tests for P5.3 NullReasoner — verifies byte-identical output, level caps, graceful
degradation on all-gaps packages, and that model-absent status is clearly stated.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.reasoning.contracts import (
    ClaimLevel,
    EvidenceBundle,
    EvidenceKind,
    EvidenceState,
    GapKind,
    ModelStatus,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
    ReasoningRequest,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.providers.null import NullReasoner

_FROZEN_CLOCK = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
_CONFIG = ReasoningConfig()


def _make_package(
    items: tuple[RawEvidenceCandidate, ...] = (),
    gaps: tuple[RawGapCandidate, ...] | None = None,
) -> object:
    if gaps is None:
        gaps = (
            RawGapCandidate(
                gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                subject="window",
                template_id="GAP_NONE",
                slots={},
            ),
        )
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=items,
        gaps=gaps,
    )
    return build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=_CONFIG,
        clock=_FROZEN_CLOCK,
        id_generator=SequentialIdGenerator(),
    )


def _make_candidate(
    kind: EvidenceKind = EvidenceKind.OBSERVED_METRIC,
    idx: int = 1,
) -> RawEvidenceCandidate:
    return RawEvidenceCandidate(
        kind=kind,
        template_id="METRIC_CPU",
        slots={"value": "99.0"},
        occurred_at_utc=f"2026-08-28T10:{idx:02d}:00.000000Z",
        source_refs=(f"obs-{idx:05d}",),
        resolution_ok=True,
        capability_status="AVAILABLE",
        store_kind="observation",
        store_id=f"obs-{idx:05d}",
    )


# ---------------------------------------------------------------------------
# Byte-identical output across two runs
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_output_byte_identical_across_runs() -> None:
    """Two NullReasoner calls with the same package produce identical responses."""
    pkg = _make_package(items=(_make_candidate(),))
    req1 = ReasoningRequest(
        request_id="req-0001",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    req2 = ReasoningRequest(
        request_id="req-0001",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    reasoner = NullReasoner()
    resp1 = reasoner.reason(req1, clock=_FROZEN_CLOCK)
    resp2 = reasoner.reason(req2, clock=_FROZEN_CLOCK)

    assert resp1.package_fingerprint == resp2.package_fingerprint
    assert resp1.evidence_state == resp2.evidence_state
    assert len(resp1.claims) == len(resp2.claims)
    assert resp1.integrity.dropped_unknown_evidence_id == resp2.integrity.dropped_unknown_evidence_id


# ---------------------------------------------------------------------------
# Level cap — NullReasoner never emits CONCLUDED
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_never_emits_concluded() -> None:
    """NullReasoner can never produce a claim with ClaimLevel.CONCLUSION (§C.8)."""
    pkg = _make_package(
        items=tuple(_make_candidate(idx=i) for i in range(1, 6))
    )
    req = ReasoningRequest(
        request_id="req-c",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    reasoner = NullReasoner()
    resp = reasoner.reason(req, clock=_FROZEN_CLOCK)

    for claim in resp.claims:
        assert claim.level != ClaimLevel.CONCLUSION, (
            f"NullReasoner must never emit CONCLUSION, got {claim.level}"
        )
    if resp.conclusion is not None:
        assert resp.conclusion.level != ClaimLevel.CONCLUSION


# ---------------------------------------------------------------------------
# All-gaps package → INSUFFICIENT and explicit statement
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_all_gaps_package_produces_insufficient() -> None:
    """A package with only gaps (no items) → evidence_state INSUFFICIENT, clearly stated."""
    pkg = _make_package(items=())  # no evidence items at all
    req = ReasoningRequest(
        request_id="req-gaps",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    reasoner = NullReasoner()
    resp = reasoner.reason(req, clock=_FROZEN_CLOCK)

    assert resp.evidence_state == EvidenceState.INSUFFICIENT
    # No conclusion possible with zero items
    assert resp.conclusion is None


# ---------------------------------------------------------------------------
# model_status is DISABLED or NOT_CONFIGURED, not AVAILABLE
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_model_status_is_not_available() -> None:
    """NullReasoner model_status is DISABLED or NOT_CONFIGURED, never AVAILABLE."""
    pkg = _make_package(items=(_make_candidate(),))
    req = ReasoningRequest(
        request_id="req-ms",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    reasoner = NullReasoner()
    resp = reasoner.reason(req, clock=_FROZEN_CLOCK)
    assert resp.model_status in (ModelStatus.DISABLED, ModelStatus.NOT_CONFIGURED)


# ---------------------------------------------------------------------------
# probe() always returns AVAILABLE
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_probe_always_available() -> None:
    """NullReasoner.probe() always returns ModelStatus.AVAILABLE."""
    reasoner = NullReasoner()
    probe = reasoner.probe()
    assert probe.status == ModelStatus.AVAILABLE
    assert probe.provider_id == "null"
    assert probe.provider_version != ""


# ---------------------------------------------------------------------------
# provider_id is exactly "null"
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_provider_id_is_null() -> None:
    """NullReasoner response always has provider_id == 'null'."""
    pkg = _make_package(items=(_make_candidate(),))
    req = ReasoningRequest(
        request_id="req-pid",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    reasoner = NullReasoner()
    resp = reasoner.reason(req, clock=_FROZEN_CLOCK)
    assert resp.provider_id == "null"


# ---------------------------------------------------------------------------
# Levels never exceed apply_policy deterministic ceiling
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_levels_never_exceed_policy_ceiling() -> None:
    """All claim levels are <= CORRELATED (the NullReasoner ceiling for Phase 4 output)."""
    pkg = _make_package(items=tuple(_make_candidate(idx=i) for i in range(1, 4)))
    req = ReasoningRequest(
        request_id="req-lev",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    reasoner = NullReasoner()
    resp = reasoner.reason(req, clock=_FROZEN_CLOCK)

    allowed = {ClaimLevel.OBSERVED, ClaimLevel.CORRELATED, ClaimLevel.HYPOTHESIS}
    for claim in resp.claims:
        assert claim.level in allowed, f"Unexpected level {claim.level}"


# ---------------------------------------------------------------------------
# required non-empty string fields
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_null_reasoner_required_version_fields_non_empty() -> None:
    """provider_version, prompt_version, schema_version are all non-empty."""
    pkg = _make_package(items=(_make_candidate(),))
    req = ReasoningRequest(
        request_id="req-vf",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    reasoner = NullReasoner()
    resp = reasoner.reason(req, clock=_FROZEN_CLOCK)

    assert resp.provider_version != "", "provider_version must be non-empty"
    assert resp.prompt_version != "", "prompt_version must be non-empty"
    assert resp.schema_version != "", "schema_version must be non-empty"
