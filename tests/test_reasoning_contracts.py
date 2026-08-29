"""Tests for P5.3 Reasoning Contracts — ReasoningRequest, ReasoningResponse, ReasoningIntegrity,
ProviderProbeResult, ProviderRawResult, and the ReasoningProvider protocol.

Each test is labelled with the bug it would catch.
"""
from __future__ import annotations

import pytest

from cortex_v1.reasoning.contracts import (
    ClaimLevel,
    EvidenceState,
    ModelStatus,
    ProviderProbeResult,
    ProviderRawResult,
    QuestionKind,
    ReasoningClaim,
    ReasoningIntegrity,
    ReasoningRequest,
    ReasoningResponse,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _minimal_integrity() -> ReasoningIntegrity:
    return ReasoningIntegrity(
        dropped_unknown_evidence_id=0,
        dropped_no_surviving_reference=0,
        dropped_language_violation=0,
        downgraded_no_reference=0,
        downgraded_causal_unsupported=0,
        downgraded_by_policy=0,
        truncated_strings=0,
        retry_used=False,
        cap_ids=(),
    )


def _minimal_claim(evidence_ids: tuple[str, ...] = ("ev-0001",)) -> ReasoningClaim:
    return ReasoningClaim(
        level=ClaimLevel.OBSERVED,
        confidence="low",
        statement="CPU utilisation was high.",
        evidence_ids=evidence_ids,
    )


def _minimal_index() -> dict[str, str]:
    """Map ev-0001 → store-id-1."""
    return {"ev-0001": "store-id-1"}


def _build_response(**overrides: object) -> ReasoningResponse:
    """Build a minimal valid ReasoningResponse, with optional field overrides."""
    defaults: dict[str, object] = {
        "request_id": "req-0001",
        "package_fingerprint": "abc123",
        "provider_id": "null",
        "provider_version": "1.0.0",
        "prompt_version": "1",
        "schema_version": "1.0.0",
        "model_status": ModelStatus.DISABLED,
        "model_name": None,
        "model_digest": None,
        "evidence_state": EvidenceState.INSUFFICIENT,
        "claims": (),
        "conclusion": None,
        "missing_evidence": (),
        "recommended_investigations": (),
        "integrity": _minimal_integrity(),
        "elapsed_ms": 0,
        "package_index": _minimal_index(),
    }
    defaults.update(overrides)
    return ReasoningResponse(**defaults)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# ReasoningResponse field presence — catches missing required fields
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_response_all_required_fields_present() -> None:
    """A valid response builds without error."""
    resp = _build_response()
    assert resp.provider_id == "null"
    assert resp.provider_version == "1.0.0"
    assert resp.prompt_version == "1"
    assert resp.schema_version == "1.0.0"


@pytest.mark.reasoning
def test_response_rejects_empty_provider_id() -> None:
    """Catches a provider that ships with an empty provider_id."""
    with pytest.raises(ValueError, match="provider_id"):
        _build_response(provider_id="")


@pytest.mark.reasoning
def test_response_rejects_empty_provider_version() -> None:
    """Catches a provider that ships with an empty provider_version."""
    with pytest.raises(ValueError, match="provider_version"):
        _build_response(provider_version="")


@pytest.mark.reasoning
def test_response_rejects_empty_prompt_version() -> None:
    """Catches a missing prompt version — two providers differ silently."""
    with pytest.raises(ValueError, match="prompt_version"):
        _build_response(prompt_version="")


@pytest.mark.reasoning
def test_response_rejects_empty_schema_version() -> None:
    """Catches a missing schema version."""
    with pytest.raises(ValueError, match="schema_version"):
        _build_response(schema_version="")


# ---------------------------------------------------------------------------
# No float confidence anywhere — catches §F.5.2 float rejection
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_claim_rejects_float_confidence() -> None:
    """ReasoningClaim must not accept a float confidence like 0.87."""
    with pytest.raises((ValueError, TypeError)):
        ReasoningClaim(
            level=ClaimLevel.OBSERVED,
            confidence=0.87,  # type: ignore[arg-type]
            statement="test",
            evidence_ids=("ev-0001",),
        )


@pytest.mark.reasoning
def test_claim_rejects_numeric_string_confidence() -> None:
    """ReasoningClaim must not accept '0.87' as confidence — only ordinal strings."""
    with pytest.raises(ValueError, match="confidence"):
        ReasoningClaim(
            level=ClaimLevel.OBSERVED,
            confidence="0.87",
            statement="test",
            evidence_ids=("ev-0001",),
        )


# ---------------------------------------------------------------------------
# Evidence id validation — catches hallucinated citations
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_response_rejects_claim_with_id_not_in_package_index() -> None:
    """ReasoningResponse raises ValueError when a claim cites ev-9999 which isn't in the index."""
    bad_claim = _minimal_claim(evidence_ids=("ev-9999",))
    with pytest.raises(ValueError, match="ev-9999"):
        _build_response(claims=(bad_claim,), package_index=_minimal_index())


@pytest.mark.reasoning
def test_response_accepts_claim_with_id_in_package_index() -> None:
    """A claim citing a real package index id builds without error."""
    good_claim = _minimal_claim(evidence_ids=("ev-0001",))
    resp = _build_response(claims=(good_claim,), package_index=_minimal_index())
    assert len(resp.claims) == 1


@pytest.mark.reasoning
def test_response_rejects_conclusion_with_id_not_in_index() -> None:
    """A conclusion citing an unknown id is rejected."""
    bad_conclusion = _minimal_claim(evidence_ids=("ev-8888",))
    with pytest.raises(ValueError, match="ev-8888"):
        _build_response(conclusion=bad_conclusion, package_index=_minimal_index())


@pytest.mark.reasoning
def test_claim_requires_at_least_one_evidence_id() -> None:
    """A claim with zero evidence_ids is rejected."""
    with pytest.raises(ValueError, match="evidence_ids"):
        ReasoningClaim(
            level=ClaimLevel.OBSERVED,
            confidence="low",
            statement="test",
            evidence_ids=(),
        )


# ---------------------------------------------------------------------------
# ProviderProbeResult — catches wrongly-typed status
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_provider_probe_result_builds() -> None:
    """ProviderProbeResult builds with all required fields."""
    result = ProviderProbeResult(
        status=ModelStatus.AVAILABLE,
        provider_id="null",
        provider_version="1.0.0",
        model_name=None,
        model_digest=None,
        detail="probe.available",
    )
    assert result.status == ModelStatus.AVAILABLE


@pytest.mark.reasoning
def test_provider_raw_result_none_text_when_not_available() -> None:
    """ProviderRawResult with non-AVAILABLE status must have raw_text=None."""
    result = ProviderRawResult(
        status=ModelStatus.UNREACHABLE,
        raw_text=None,
        elapsed_ms=50,
        truncated=False,
    )
    assert result.raw_text is None


@pytest.mark.reasoning
def test_provider_raw_result_rejects_text_when_not_available() -> None:
    """raw_text must be None unless status is AVAILABLE."""
    with pytest.raises(ValueError, match="raw_text"):
        ProviderRawResult(
            status=ModelStatus.UNREACHABLE,
            raw_text="some response text",
            elapsed_ms=50,
            truncated=False,
        )


# ---------------------------------------------------------------------------
# ReasoningRequest
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_reasoning_request_builds_with_valid_package() -> None:
    """ReasoningRequest can be built with a valid package and question_kind."""
    from datetime import UTC, datetime

    from cortex_v1.core.clock import FrozenClock
    from cortex_v1.core.configuration import ReasoningConfig
    from cortex_v1.core.events.ids import SequentialIdGenerator
    from cortex_v1.reasoning.contracts import (
        EvidenceBundle,
        EvidenceKind,
        GapKind,
        QuestionKind,
        RawEvidenceCandidate,
        RawGapCandidate,
    )
    from cortex_v1.reasoning.evidence import build_evidence_package

    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    config = ReasoningConfig()
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(
            RawEvidenceCandidate(
                kind=EvidenceKind.OBSERVED_METRIC,
                template_id="METRIC_CPU",
                slots={"value": "99.0"},
                occurred_at_utc="2026-08-28T10:30:00.000000Z",
                source_refs=("obs-00001",),
                resolution_ok=True,
                capability_status="AVAILABLE",
                store_kind="observation",
                store_id="obs-00001",
            ),
        ),
        gaps=(RawGapCandidate(
            gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
            subject="window",
            template_id="GAP_NONE",
            slots={},
        ),),
    )
    pkg = build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=config,
        clock=clock,
        id_generator=SequentialIdGenerator(),
    )
    request = ReasoningRequest(
        request_id="req-0001",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    assert request.package.fingerprint == pkg.fingerprint


# ---------------------------------------------------------------------------
# Enum membership — catches wrong string enum values
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_all_question_kinds_are_enumerable() -> None:
    """All six QuestionKind values load without error."""
    kinds = [
        QuestionKind.WHY_SLOW_NOW,
        QuestionKind.WHAT_CHANGED,
        QuestionKind.WHAT_HAPPENED_AT,
        QuestionKind.IS_THIS_RECURRING,
        QuestionKind.WHAT_IS_UNUSUAL,
        QuestionKind.WHAT_SHOULD_I_CHECK,
    ]
    assert len(kinds) == 6


@pytest.mark.reasoning
def test_all_model_statuses_are_enumerable() -> None:
    """All seven ModelStatus values load without error."""
    statuses = [
        ModelStatus.AVAILABLE,
        ModelStatus.NOT_CONFIGURED,
        ModelStatus.DISABLED,
        ModelStatus.UNREACHABLE,
        ModelStatus.MODEL_MISSING,
        ModelStatus.TIMED_OUT,
        ModelStatus.VALIDATION_FAILED,
    ]
    assert len(statuses) == 7


@pytest.mark.reasoning
def test_all_claim_levels_are_enumerable() -> None:
    """All four ClaimLevel values load without error."""
    levels = [
        ClaimLevel.OBSERVED,
        ClaimLevel.CORRELATED,
        ClaimLevel.HYPOTHESIS,
        ClaimLevel.CONCLUSION,
    ]
    assert len(levels) == 4
