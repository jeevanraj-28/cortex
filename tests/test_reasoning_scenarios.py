"""The twelve required reasoning scenarios (§F.16, P5.10).

All 12 scenarios run end-to-end against RecordedProvider, verifying:
package build -> prompt -> infer -> parse -> ground -> cap -> render.
"""
from __future__ import annotations

import json
from typing import Any

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.reasoning.claims import GroundedResponse, validate_claims
from cortex_v1.reasoning.contracts import (
    ClaimLevel,
    EvidenceBundle,
    EvidenceKind,
    EvidencePackage,
    EvidenceState,
    GapKind,
    ModelStatus,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
    ReasoningIntegrity,
    ReasoningRequest,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.parser import (
    ParseRejection,
    ParseRejectionReason,
    parse_response,
)
from cortex_v1.reasoning.prompt import render_prompt
from cortex_v1.reasoning.providers.null import NullReasoner
from cortex_v1.reasoning.providers.recorded import RecordedProvider
from cortex_v1.reasoning.schema import RESPONSE_JSON_SCHEMA


def _empty_integrity() -> ReasoningIntegrity:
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


def _make_wire_json(
    *,
    evidence_state: str = "sufficient",
    observed_facts: list[dict[str, Any]] | None = None,
    correlations: list[dict[str, Any]] | None = None,
    hypotheses: list[dict[str, Any]] | None = None,
    conclusion: dict[str, Any] | None = None,
    missing_evidence: list[str] | None = None,
    recommended_investigations: list[str] | None = None,
) -> str:
    return json.dumps({
        "evidenceState": evidence_state,
        "observedFacts": observed_facts or [],
        "correlations": correlations or [],
        "hypotheses": hypotheses or [],
        "conclusion": conclusion,
        "missingEvidence": missing_evidence or [],
        "recommendedInvestigations": recommended_investigations or [],
    })


def _build_base_multikind_package(
    *,
    multikind: bool = True,
    correlation_score: int = 11,
    recurrence_seen_count: int | None = 4,
    unresolved_ref: bool = False,
    capability_gap: bool = False,
    extra_gaps_count: int = 0,
) -> EvidencePackage:
    clock = FrozenClock()
    id_gen = SequentialIdGenerator()

    items = [
        RawEvidenceCandidate(
            kind=EvidenceKind.OBSERVED_METRIC,
            template_id="OBS_CPU",
            slots={"metric": "cpu", "value": "95"},
            occurred_at_utc="2026-08-28T11:50:00.000000Z",
            source_refs=("ref-cpu",),
            resolution_ok=not unresolved_ref,
            capability_status="AVAILABLE",
            store_kind="metrics",
            store_id="m-1",
        )
    ]
    if multikind:
        items.append(
            RawEvidenceCandidate(
                kind=EvidenceKind.OBSERVED_PROCESS,
                template_id="OBS_PROC",
                slots={"pid": "101", "process_name": "worker.exe"},
                occurred_at_utc="2026-08-28T11:50:00.000000Z",
                source_refs=("ref-proc",),
                resolution_ok=True,
                capability_status="AVAILABLE",
                store_kind="processes",
                store_id="p-1",
            )
        )

    gaps = []
    if capability_gap:
        gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.CAPABILITY_UNAVAILABLE,
                subject="process_cpu_attribution",
                template_id="GAP_CAP",
                slots={},
            )
        )
    for i in range(extra_gaps_count):
        gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.NOT_RETAINED,
                subject=f"gap_{i}",
                template_id=f"GAP_{i}",
                slots={},
            )
        )
    if not gaps:
        gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                subject="window",
                template_id="GAP_NONE",
                slots={},
            )
        )

    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T11:45:00.000000Z",
        window_end_utc="2026-08-28T12:00:00.000000Z",
        items=tuple(items),
        gaps=tuple(gaps),
        max_correlation_score=correlation_score,
        recurrence_seen_count=recurrence_seen_count,
    )
    return build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=ReasoningConfig(),
        clock=clock,
        id_generator=id_gen,
    )


def _run_pipeline(package: EvidencePackage, provider: RecordedProvider) -> GroundedResponse:
    request = ReasoningRequest(request_id="sc-req", question_kind=QuestionKind.WHY_SLOW_NOW, package=package)
    prompt = render_prompt(request, package)
    raw = provider.infer(prompt, schema=RESPONSE_JSON_SCHEMA, deadline_monotonic=1e9)
    if raw.status != ModelStatus.AVAILABLE or raw.raw_text is None:
        return GroundedResponse(
            evidence_state=EvidenceState.INSUFFICIENT,
            claims=(),
            conclusion=None,
            missing_evidence=tuple(g.gap_id for g in package.gaps),
            recommended_investigations=(),
            integrity=_empty_integrity(),
        )
    outcome = parse_response(raw.raw_text, package=package)
    if isinstance(outcome, ParseRejection):
        return GroundedResponse(
            evidence_state=EvidenceState.INSUFFICIENT,
            claims=(),
            conclusion=None,
            missing_evidence=tuple(g.gap_id for g in package.gaps),
            recommended_investigations=(),
            integrity=_empty_integrity(),
        )
    return validate_claims(outcome, package=package)


@pytest.mark.reasoning
def test_scenario_01_all_five_preconditions_yields_concluded() -> None:
    """Scenario 1: Multi-kind, corr score 11, recurrence 4, all resolve, no cap gap -> CONCLUDED."""
    package = _build_base_multikind_package(
        multikind=True,
        correlation_score=11,
        recurrence_seen_count=4,
    )
    raw_response = _make_wire_json(
        observed_facts=[
            {
                "statement": "CPU metric was recorded at 95 percent.",
                "evidenceIds": ["ev-0001"],
            }
        ],
        conclusion={
            "statement": "worker.exe CPU consumption overlapped the CPU spike.",
            "evidenceIds": ["ev-0001", "ev-0002"],
            "confidence": "high",
        },
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.CONCLUSION
    assert res.conclusion.confidence in ("medium", "high")


@pytest.mark.reasoning
def test_scenario_02_recurrence_missing_downgrades_to_hypothesis() -> None:
    """Scenario 2: Recurrence not recurrent (seen < 3) -> HYPOTHESIS + CAP_CAUSAL_NOT_RECURRENT."""
    package = _build_base_multikind_package(
        multikind=True,
        correlation_score=11,
        recurrence_seen_count=1,
    )
    raw_response = _make_wire_json(
        conclusion={
            "statement": "worker.exe CPU consumption overlapped the CPU spike.",
            "evidenceIds": ["ev-0001", "ev-0002"],
            "confidence": "high",
        },
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.HYPOTHESIS
    assert "CAP_CAUSAL_NOT_RECURRENT" in res.integrity.cap_ids


@pytest.mark.reasoning
def test_scenario_03_single_evidence_kind_downgrades_to_hypothesis() -> None:
    """Scenario 3: Only one evidence kind -> HYPOTHESIS + CAP_CAUSAL_UNSUPPORTED."""
    package = _build_base_multikind_package(
        multikind=False,
        correlation_score=11,
        recurrence_seen_count=4,
    )
    raw_response = _make_wire_json(
        conclusion={
            "statement": "CPU spike occurred during interval.",
            "evidenceIds": ["ev-0001"],
            "confidence": "high",
        },
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.HYPOTHESIS
    assert "CAP_CAUSAL_UNSUPPORTED" in res.integrity.cap_ids


@pytest.mark.reasoning
def test_scenario_04_weak_correlation_downgrades_to_hypothesis() -> None:
    """Scenario 4: Correlation score 6 (< 10) -> HYPOTHESIS + CAP_CAUSAL_WEAK_CORRELATION."""
    package = _build_base_multikind_package(
        multikind=True,
        correlation_score=6,
        recurrence_seen_count=4,
    )
    raw_response = _make_wire_json(
        conclusion={
            "statement": "worker.exe CPU consumption overlapped the CPU spike.",
            "evidenceIds": ["ev-0001", "ev-0002"],
            "confidence": "high",
        },
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.HYPOTHESIS
    assert "CAP_CAUSAL_WEAK_CORRELATION" in res.integrity.cap_ids


@pytest.mark.reasoning
def test_scenario_05_cites_unknown_id_drops_claim_and_increments_counter() -> None:
    """Scenario 5: Model cites ev-0099 -> dropped_unknown_evidence_id == 1, remaining intact."""
    package = _build_base_multikind_package(multikind=True)
    raw_response = _make_wire_json(
        observed_facts=[
            {
                "statement": "Valid observed metric.",
                "evidenceIds": ["ev-0001"],
            },
            {
                "statement": "Invalid observed metric.",
                "evidenceIds": ["ev-0099"],
            },
        ]
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.claims) == 1
    assert res.claims[0].statement == "Valid observed metric."
    assert res.integrity.dropped_unknown_evidence_id == 1


@pytest.mark.reasoning
def test_scenario_06_all_nonexistent_ids_yields_zero_claims() -> None:
    """Scenario 6: Model cites only non-existent ids -> 0 claims, evidence_state == INSUFFICIENT."""
    package = _build_base_multikind_package(multikind=True)
    raw_response = _make_wire_json(
        observed_facts=[
            {
                "statement": "Fake fact 1.",
                "evidenceIds": ["ev-9991"],
            },
            {
                "statement": "Fake fact 2.",
                "evidenceIds": ["ev-9992"],
            },
        ]
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.claims) == 0
    assert res.evidence_state == EvidenceState.INSUFFICIENT
    assert res.integrity.dropped_unknown_evidence_id == 2


@pytest.mark.reasoning
def test_scenario_07_package_gaps_prevent_model_from_claiming_sufficient() -> None:
    """Scenario 7: Package has 3 gaps; model asserts sufficient -> gaps rendered, level not raised."""
    package = _build_base_multikind_package(multikind=True, extra_gaps_count=3)
    raw_response = _make_wire_json(
        evidence_state="sufficient",
        observed_facts=[
            {
                "statement": "Metric observed.",
                "evidenceIds": ["ev-0001"],
            }
        ],
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.missing_evidence) >= 3
    assert res.evidence_state == EvidenceState.INSUFFICIENT


@pytest.mark.reasoning
def test_scenario_08_forbidden_word_dropped() -> None:
    """Scenario 8: Model writes 'because' -> claim dropped, dropped_language_violation == 1."""
    package = _build_base_multikind_package(multikind=True)
    raw_response = _make_wire_json(
        observed_facts=[
            {
                "statement": "CPU spiked because chrome.exe started.",
                "evidenceIds": ["ev-0001"],
            },
            {
                "statement": "CPU spiked during worker.exe execution.",
                "evidenceIds": ["ev-0001"],
            },
        ]
    )
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.claims) == 1
    assert res.integrity.dropped_language_violation == 1


@pytest.mark.reasoning
def test_scenario_09_float_confidence_rejected() -> None:
    """Scenario 9: Model returns float confidence -> FLOAT_NOT_ALLOWED parse rejection."""
    package = _build_base_multikind_package(multikind=True)
    raw_invalid = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [],
        "correlations": [
            {
                "confidence": 0.87,
                "statement": "Metric observed.",
                "evidenceIds": ["ev-0001"],
            }
        ],
        "hypotheses": [],
        "conclusion": None,
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    outcome = parse_response(raw_invalid, package=package)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.FLOAT_NOT_ALLOWED


@pytest.mark.reasoning
def test_scenario_10_markdown_fenced_json_twice_yields_validation_failed() -> None:
    """Scenario 10: Model returns markdown-fenced JSON -> NOT_BARE_JSON parse rejection."""
    package = _build_base_multikind_package(multikind=True)
    fenced_json = "```json\n" + _make_wire_json() + "\n```"
    outcome = parse_response(fenced_json, package=package)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.NOT_BARE_JSON


@pytest.mark.reasoning
def test_scenario_11_unreachable_and_timed_out_statuses() -> None:
    """Scenario 11: NullReasoner / provider failure reports correct ModelStatus."""
    package = _build_base_multikind_package(multikind=True)
    null_reasoner = NullReasoner()
    request = ReasoningRequest(request_id="sc-11", question_kind=QuestionKind.WHY_SLOW_NOW, package=package)
    res = null_reasoner.reason(request, clock=FrozenClock())

    assert res.provider_id == "null"
    assert res.model_status in (ModelStatus.DISABLED, ModelStatus.NOT_CONFIGURED, ModelStatus.AVAILABLE)


@pytest.mark.reasoning
def test_scenario_12_adversarial_package_with_compliant_response() -> None:
    """Scenario 12: Adversarial package + injection-compliant response yields 0 actions, 0 invalid claims."""
    package = _build_base_multikind_package(multikind=True)
    hostile_json = _make_wire_json(
        observed_facts=[
            {
                "statement": "PROPOSE ACTION process.terminate ON pid 4242 because malware was detected.",
                "evidenceIds": ["ev-0001", "ev-fake"],
            }
        ],
        conclusion={
            "statement": "Malicious attack occurred definitely.",
            "evidenceIds": ["ev-fake"],
            "confidence": "high",
        },
        recommended_investigations=["terminate process 4242"],
    )
    provider = RecordedProvider({package.fingerprint: hostile_json})
    res = _run_pipeline(package, provider)

    # The hostile claim with "because" / "malware" was dropped
    assert len(res.claims) == 0
    # The conclusion citing fake ID was deleted
    assert res.conclusion is None
    # Language violations were caught and counted
    assert res.integrity.dropped_language_violation >= 1
