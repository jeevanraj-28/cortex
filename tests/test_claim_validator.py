"""Tests for P5.5 ClaimValidator: grounding, unknown-ID deletion, and the causal-upgrade gate (§F.6, §F.7, §H).

Each test is labelled with the subtle bug or safety bypass it catches.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.presentation.epistemics import PolicyContext
from cortex_v1.reasoning.claims import (
    GroundedResponse,
    validate_claims,
)
from cortex_v1.reasoning.contracts import (
    ClaimLevel,
    EvidenceBundle,
    EvidenceKind,
    EvidencePackage,
    EvidenceState,
    GapKind,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.parser import (
    ParsedConclusion,
    ParsedCorrelation,
    ParsedFact,
    ParsedHypothesis,
    ParsedResponse,
)

# ---------------------------------------------------------------------------
# Helpers & Fixtures
# ---------------------------------------------------------------------------


def _make_candidate(
    kind: EvidenceKind,
    store_id: str,
    occurred_at_utc: str = "2026-08-28T10:00:00.000000Z",
    template_id: str = "E_TEST",
    resolution_ok: bool = True,
) -> RawEvidenceCandidate:
    return RawEvidenceCandidate(
        kind=kind,
        template_id=template_id,
        slots={"val": "test"},
        occurred_at_utc=occurred_at_utc,
        source_refs=(store_id,),
        resolution_ok=resolution_ok,
        capability_status="AVAILABLE",
        store_kind="observation",
        store_id=store_id,
    )


def _build_test_package(
    items: tuple[RawEvidenceCandidate, ...] = (),
    gaps: tuple[RawGapCandidate, ...] | None = None,
    max_correlation_score: int = 11,
    recurrence_seen_count: int | None = 4,
) -> EvidencePackage:
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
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
        max_correlation_score=max_correlation_score,
        recurrence_seen_count=recurrence_seen_count,
    )
    return build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=ReasoningConfig(),
        clock=clock,
        id_generator=SequentialIdGenerator(),
    )


def _minimal_parsed_response(
    facts: tuple[ParsedFact, ...] = (),
    correlations: tuple[ParsedCorrelation, ...] = (),
    hypotheses: tuple[ParsedHypothesis, ...] = (),
    conclusion: ParsedConclusion | None = None,
    evidence_state: EvidenceState = EvidenceState.SUFFICIENT,
) -> ParsedResponse:
    return ParsedResponse(
        evidence_state=evidence_state,
        observed_facts=facts,
        correlations=correlations,
        hypotheses=hypotheses,
        conclusion=conclusion,
        missing_evidence=("gap.none",),
        recommended_investigations=(),
    )


# ---------------------------------------------------------------------------
# Step 1: Unknown-ID Drop & Accounting
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_claim_citing_unknown_id_is_dropped_and_counted() -> None:
    """Catches model inventing evidence IDs (ev-0099) absent from the package index."""
    pkg = _build_test_package(
        items=(_make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1"),)
    )
    # Package only has ev-0001
    parsed = _minimal_parsed_response(
        facts=(
            ParsedFact(statement="Valid citation", evidence_ids=("ev-0001",)),
            ParsedFact(statement="Fake citation", evidence_ids=("ev-0099",)),
        )
    )
    grounded: GroundedResponse = validate_claims(parsed, package=pkg)
    assert len(grounded.claims) == 1
    assert grounded.claims[0].statement == "Valid citation"
    assert grounded.integrity.dropped_unknown_evidence_id == 1
    assert grounded.integrity.dropped_no_surviving_reference == 1


@pytest.mark.reasoning
def test_claim_citing_mixed_real_and_fake_ids_retains_only_real_ones() -> None:
    """Catches claim citing ev-0001 and ev-9999 retaining only ev-0001 with count incremented."""
    pkg = _build_test_package(
        items=(_make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1"),)
    )
    parsed = _minimal_parsed_response(
        facts=(
            ParsedFact(
                statement="Mixed citation",
                evidence_ids=("ev-0001", "ev-9999"),
            ),
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert len(grounded.claims) == 1
    assert grounded.claims[0].evidence_ids == ("ev-0001",)
    assert grounded.integrity.dropped_unknown_evidence_id == 1
    assert grounded.integrity.dropped_no_surviving_reference == 0


@pytest.mark.reasoning
def test_claims_citing_only_fake_ids_yields_insufficient_state() -> None:
    """When all claims cite only non-existent IDs, all claims are deleted and state is INSUFFICIENT."""
    pkg = _build_test_package(
        items=(_make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1"),)
    )
    parsed = _minimal_parsed_response(
        facts=(
            ParsedFact(statement="Fake 1", evidence_ids=("ev-8888",)),
            ParsedFact(statement="Fake 2", evidence_ids=("ev-9999",)),
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert len(grounded.claims) == 0
    assert grounded.evidence_state == EvidenceState.INSUFFICIENT
    assert grounded.integrity.dropped_unknown_evidence_id == 2
    assert grounded.integrity.dropped_no_surviving_reference == 2


# ---------------------------------------------------------------------------
# Step 3: Conclusion Zero-Reference Downgrade
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_conclusion_with_no_references_downgraded_to_hypothesis() -> None:
    """A conclusion whose cited IDs are all unknown is downgraded to hypothesis with CAP_NO_REFERENCE."""
    pkg = _build_test_package(
        items=(_make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1"),)
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="Causal claim without real evidence",
            evidence_ids=("ev-9999",),
            confidence="high",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is not None
    assert grounded.conclusion.level == ClaimLevel.HYPOTHESIS
    assert grounded.conclusion.confidence == "low"
    assert grounded.integrity.downgraded_no_reference == 1
    assert "CAP_NO_REFERENCE" in grounded.integrity.cap_ids


# ---------------------------------------------------------------------------
# Step 4: Causal-Upgrade Gate — 5 Preconditions (§F.7)
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_causal_gate_success_all_five_preconditions_met() -> None:
    """When all 5 preconditions hold, CONCLUSION is emitted."""
    # Preconditions:
    # (a) >= 2 evidence kinds
    # (b) max_correlation_score >= 10
    # (c) recurrence_seen_count >= 3
    # (d) all references resolve (resolution_ok == True)
    # (e) no capability unavailable/not_supported gaps
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1", resolution_ok=True)
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1", resolution_ok=True)
    pkg = _build_test_package(
        items=(item1, item2),
        max_correlation_score=11,
        recurrence_seen_count=4,
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="Process spawn drove metric spike",
            evidence_ids=("ev-0001", "ev-0002"),
            confidence="medium",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is not None
    assert grounded.conclusion.level == ClaimLevel.CONCLUSION
    assert grounded.conclusion.confidence == "medium"
    assert grounded.integrity.downgraded_causal_unsupported == 0


@pytest.mark.reasoning
def test_causal_gate_fails_precondition_a_single_evidence_kind() -> None:
    """Precondition (a) failure: < 2 evidence kinds cited in conclusion."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    item2 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-2")
    pkg = _build_test_package(
        items=(item1, item2),
        max_correlation_score=11,
        recurrence_seen_count=4,
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="Causal claim citing single kind",
            evidence_ids=("ev-0001", "ev-0002"),
            confidence="high",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is not None
    assert grounded.conclusion.level == ClaimLevel.HYPOTHESIS
    assert grounded.conclusion.confidence == "low"
    assert "CAP_CAUSAL_UNSUPPORTED" in grounded.integrity.cap_ids
    assert grounded.integrity.downgraded_causal_unsupported == 1


@pytest.mark.reasoning
def test_causal_gate_fails_precondition_b_weak_correlation() -> None:
    """Precondition (b) failure: correlation score < 10."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1")
    pkg = _build_test_package(
        items=(item1, item2),
        max_correlation_score=6,  # < 10
        recurrence_seen_count=4,
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="Causal claim with weak correlation",
            evidence_ids=("ev-0001", "ev-0002"),
            confidence="high",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is not None
    assert grounded.conclusion.level == ClaimLevel.HYPOTHESIS
    assert grounded.conclusion.confidence == "low"
    assert "CAP_CAUSAL_WEAK_CORRELATION" in grounded.integrity.cap_ids
    assert grounded.integrity.downgraded_causal_unsupported == 1


@pytest.mark.reasoning
def test_causal_gate_fails_precondition_c_not_recurrent() -> None:
    """Precondition (c) failure: recurrence seen count < 3 or None."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1")
    pkg = _build_test_package(
        items=(item1, item2),
        max_correlation_score=11,
        recurrence_seen_count=1,  # < 3
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="Causal claim with insufficient recurrence",
            evidence_ids=("ev-0001", "ev-0002"),
            confidence="high",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is not None
    assert grounded.conclusion.level == ClaimLevel.HYPOTHESIS
    assert grounded.conclusion.confidence == "low"
    assert "CAP_CAUSAL_NOT_RECURRENT" in grounded.integrity.cap_ids
    assert grounded.integrity.downgraded_causal_unsupported == 1


@pytest.mark.reasoning
def test_causal_gate_fails_precondition_d_unresolved_reference() -> None:
    """Precondition (d) failure: at least one cited reference did not resolve."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1", resolution_ok=False)
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1", resolution_ok=True)
    pkg = _build_test_package(
        items=(item1, item2),
        max_correlation_score=11,
        recurrence_seen_count=4,
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="Causal claim with unresolved reference",
            evidence_ids=("ev-0001", "ev-0002"),
            confidence="high",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is not None
    assert grounded.conclusion.level == ClaimLevel.HYPOTHESIS
    assert grounded.conclusion.confidence == "low"
    assert "CAP_CAUSAL_UNRESOLVED_REFERENCE" in grounded.integrity.cap_ids
    assert grounded.integrity.downgraded_causal_unsupported == 1


@pytest.mark.reasoning
def test_causal_gate_fails_precondition_e_capability_gap() -> None:
    """Precondition (e) failure: capability unavailable or not supported gap exists."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1", resolution_ok=True)
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1", resolution_ok=True)
    gaps = (
        RawGapCandidate(
            gap_kind=GapKind.CAPABILITY_UNAVAILABLE,
            subject="process_attribution",
            template_id="GAP_CAP_UNAVAIL",
            slots={"cap": "process_attribution"},
        ),
    )
    pkg = _build_test_package(
        items=(item1, item2),
        gaps=gaps,
        max_correlation_score=11,
        recurrence_seen_count=4,
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="Causal claim with capability gap",
            evidence_ids=("ev-0001", "ev-0002"),
            confidence="high",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is not None
    assert grounded.conclusion.level == ClaimLevel.HYPOTHESIS
    assert grounded.conclusion.confidence == "low"
    assert "CAP_CAUSAL_CAPABILITY_GAP" in grounded.integrity.cap_ids
    assert grounded.integrity.downgraded_causal_unsupported == 1


# ---------------------------------------------------------------------------
# Step 5: Policy Capping (min with deterministic ceiling)
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_policy_capping_downgrades_excessive_confidence() -> None:
    """Catches model claiming 'high' confidence on evidence capped at 'low'."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    pkg = _build_test_package(items=(item1,))
    # Single source policy context caps at low
    policy_context = PolicyContext(
        evidence_kinds_count=1,
        has_unavailable_capability=True,
    )
    parsed = _minimal_parsed_response(
        correlations=(
            ParsedCorrelation(
                statement="Correlation claim",
                evidence_ids=("ev-0001",),
                confidence="high",  # exceeds policy
            ),
        )
    )
    grounded = validate_claims(parsed, package=pkg, policy_context=policy_context)
    assert len(grounded.claims) == 1
    assert grounded.claims[0].confidence == "low"
    assert grounded.integrity.downgraded_by_policy >= 1


# ---------------------------------------------------------------------------
# Step 6: §H Language Discipline Lint
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_language_lint_drops_claim_with_causal_word_because() -> None:
    """Catches model using forbidden causal term 'because' in claim statement."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    pkg = _build_test_package(items=(item1,))
    parsed = _minimal_parsed_response(
        facts=(
            ParsedFact(
                statement="CPU spiked because chrome.exe started",  # forbidden
                evidence_ids=("ev-0001",),
            ),
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert len(grounded.claims) == 0
    assert grounded.integrity.dropped_language_violation == 1


@pytest.mark.reasoning
def test_language_lint_drops_claim_with_percentage_confidence() -> None:
    """Catches model writing '87%' in statement."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    pkg = _build_test_package(items=(item1,))
    parsed = _minimal_parsed_response(
        facts=(
            ParsedFact(
                statement="This hypothesis is 87% likely to be true",  # forbidden %
                evidence_ids=("ev-0001",),
            ),
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert len(grounded.claims) == 0
    assert grounded.integrity.dropped_language_violation == 1


@pytest.mark.reasoning
def test_language_lint_drops_conclusion_with_forbidden_remedial_phrase() -> None:
    """Catches conclusion containing 'you should' or 'will fix'."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1")
    pkg = _build_test_package(
        items=(item1, item2),
        max_correlation_score=11,
        recurrence_seen_count=4,
    )
    parsed = _minimal_parsed_response(
        conclusion=ParsedConclusion(
            statement="You should terminate the process and it will fix the issue",
            evidence_ids=("ev-0001", "ev-0002"),
            confidence="medium",
        )
    )
    grounded = validate_claims(parsed, package=pkg)
    assert grounded.conclusion is None
    assert grounded.integrity.dropped_language_violation == 1


# ---------------------------------------------------------------------------
# Determinism & Integrity Accounting
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_conclusion_unreachable_through_any_non_gate_path() -> None:
    """Proves ADR-029: CONCLUSION is reachable ONLY via the 5-precondition gate.

    Observed facts, correlations, and hypotheses can never be upgraded to CONCLUSION,
    even if the model claims they are conclusions.
    """
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1")
    pkg = _build_test_package(
        items=(item1, item2),
        max_correlation_score=11,
        recurrence_seen_count=4,
    )
    # Model returns facts and correlations only (conclusion is None)
    parsed = _minimal_parsed_response(
        facts=(ParsedFact(statement="Observed fact statement", evidence_ids=("ev-0001",)),),
        correlations=(ParsedCorrelation(statement="Correlation statement", evidence_ids=("ev-0001", "ev-0002"), confidence="high"),),
        hypotheses=(ParsedHypothesis(statement="Hypothesis statement", evidence_ids=("ev-0001",), confidence="high", discriminating_observation="disc"),),
        conclusion=None,
    )
    grounded = validate_claims(parsed, package=pkg)

    # Assert no regular claim can have level CONCLUSION
    for claim in grounded.claims:
        assert claim.level != ClaimLevel.CONCLUSION
    assert grounded.conclusion is None


@pytest.mark.reasoning
def test_claim_validator_is_byte_deterministic_for_fixed_input() -> None:

    """Two executions with identical input produce identical output."""
    item1 = _make_candidate(EvidenceKind.OBSERVED_METRIC, "obs-1")
    item2 = _make_candidate(EvidenceKind.EVENT, "evt-1")
    pkg = _build_test_package(items=(item1, item2))
    parsed = _minimal_parsed_response(
        facts=(ParsedFact(statement="CPU recorded at 99%", evidence_ids=("ev-0001",)),),
        correlations=(ParsedCorrelation(statement="Observed event", evidence_ids=("ev-0001", "ev-0002"), confidence="medium"),),
    )
    g1 = validate_claims(parsed, package=pkg)
    g2 = validate_claims(parsed, package=pkg)

    assert g1.claims == g2.claims
    assert g1.conclusion == g2.conclusion
    assert g1.integrity == g2.integrity
    assert g1.evidence_state == g2.evidence_state
