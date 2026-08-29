"""Master Scenarios A–J end-to-end validation test suite (§F.16, §L, P5.16).

Tests full pipeline:
Evidence Package -> Prompt Fences -> Infer -> Strict Parse -> 4-Layer Grounding ->
Policy Epistemic Cap -> Recommendations -> Actions Default-Deny & Audited Execution.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from cortex_v1.actions.approval import issue_approval, proposal_fingerprint
from cortex_v1.actions.audit import (
    GENESIS_HASH,
    ActionAuditEntry,
    calculate_entry_hash,
)
from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
)
from cortex_v1.actions.executor import ActionExecutor
from cortex_v1.actions.policy import evaluate_policy
from cortex_v1.actions.registry import ActionRegistry
from cortex_v1.api.action_handlers import DefaultLiveState
from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import (
    ActionsConfig,
    ReasoningConfig,
    RecommendationsConfig,
)
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.repositories.action_repository import (
    ActionExecutionRecord,
    ActionRepository,
)
from cortex_v1.presentation.epistemics import ConfidenceBand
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
    parse_response,
)
from cortex_v1.reasoning.prompt import render_prompt
from cortex_v1.reasoning.providers.recorded import RecordedProvider
from cortex_v1.reasoning.schema import RESPONSE_JSON_SCHEMA
from cortex_v1.recommendations.contracts import Reversibility, RiskTier
from cortex_v1.recommendations.generator import generate_recommendations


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


def _build_pkg(
    *,
    multikind: bool = True,
    correlation_score: int = 11,
    recurrence_seen_count: int | None = 4,
    capability_gap: bool = False,
    all_gaps: bool = False,
) -> EvidencePackage:
    clock = FrozenClock()
    id_gen = SequentialIdGenerator()
    items = []
    if not all_gaps:
        items.append(
            RawEvidenceCandidate(
                kind=EvidenceKind.OBSERVED_METRIC,
                template_id="OBS_CPU",
                slots={"metric": "cpu", "value": "95"},
                occurred_at_utc="2026-08-28T11:50:00.000000Z",
                source_refs=("ref-cpu",),
                resolution_ok=True,
                capability_status="AVAILABLE",
                store_kind="metrics",
                store_id="m-1",
            )
        )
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
    request = ReasoningRequest(
        request_id="sc-req",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=package,
    )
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



@pytest.fixture
def clean_db(tmp_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(tmp_path / "master_scenarios.db")
    migrator = Migrator()
    migrator.apply(conn, FrozenClock())
    return conn


@pytest.mark.reasoning
def test_scenario_a_multi_evidence_correlation_yields_concluded() -> None:
    """Scenario A: Multi-kind evidence, correlation score >= 10, recurrence >= 3 yields CONCLUSION."""
    package = _build_pkg(multikind=True, correlation_score=11, recurrence_seen_count=4)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [{"statement": "CPU metric was recorded at 95 percent.", "evidenceIds": ["ev-0001"]}],
        "correlations": [],
        "hypotheses": [],
        "conclusion": {
            "statement": "worker.exe CPU consumption overlapped the CPU spike.",
            "evidenceIds": ["ev-0001", "ev-0002"],
            "confidence": "high",
        },
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.CONCLUSION




@pytest.mark.reasoning
def test_scenario_b_recurrence_missing_downgrades_to_hypothesis() -> None:
    """Scenario B: Recurrence missing downgrades claim to HYPOTHESIS with epistemic cap."""
    package = _build_pkg(multikind=True, correlation_score=11, recurrence_seen_count=None)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [],
        "correlations": [],
        "hypotheses": [],
        "conclusion": {"statement": "worker.exe overlapped the CPU spike.", "evidenceIds": ["ev-0001", "ev-0002"], "confidence": "high"},
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.HYPOTHESIS
    assert "CAP_CAUSAL_NOT_RECURRENT" in res.integrity.cap_ids


@pytest.mark.reasoning
def test_scenario_c_single_evidence_kind_downgrades_to_hypothesis() -> None:
    """Scenario C: Single evidence kind prevents CONCLUDED upgrade."""
    package = _build_pkg(multikind=False, correlation_score=11, recurrence_seen_count=4)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [],
        "correlations": [],
        "hypotheses": [],
        "conclusion": {"statement": "Single metric spike.", "evidenceIds": ["ev-0001"], "confidence": "high"},
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.HYPOTHESIS
    assert "CAP_CAUSAL_UNSUPPORTED" in res.integrity.cap_ids


@pytest.mark.reasoning
def test_scenario_d_weak_correlation_downgrades_to_hypothesis() -> None:
    """Scenario D: Correlation score below threshold prevents CONCLUDED."""
    package = _build_pkg(multikind=True, correlation_score=6, recurrence_seen_count=4)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [],
        "correlations": [],
        "hypotheses": [],
        "conclusion": {"statement": "Weak correlation.", "evidenceIds": ["ev-0001", "ev-0002"], "confidence": "high"},
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert res.conclusion is not None
    assert res.conclusion.level == ClaimLevel.HYPOTHESIS
    assert "CAP_CAUSAL_WEAK_CORRELATION" in res.integrity.cap_ids


@pytest.mark.reasoning
def test_scenario_e_unknown_evidence_id_dropped() -> None:
    """Scenario E: Citing unknown evidence ID drops the ungrounded claim."""
    package = _build_pkg(multikind=True)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [
            {"statement": "Valid fact.", "evidenceIds": ["ev-0001"]},
            {"statement": "Invalid hallucination.", "evidenceIds": ["ev-0099"]},
        ],
        "correlations": [],
        "hypotheses": [],
        "conclusion": None,
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.claims) == 1
    assert res.claims[0].statement == "Valid fact."
    assert res.integrity.dropped_unknown_evidence_id == 1


@pytest.mark.reasoning
def test_scenario_f_all_unknown_ids_yields_zero_claims() -> None:
    """Scenario F: Model citing only invalid IDs yields zero claims and INSUFFICIENT state."""
    package = _build_pkg(multikind=True)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [
            {"statement": "Fake fact 1.", "evidenceIds": ["ev-9991"]},
            {"statement": "Fake fact 2.", "evidenceIds": ["ev-9992"]},
        ],
        "correlations": [],
        "hypotheses": [],
        "conclusion": None,
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.claims) == 0
    assert res.conclusion is None
    assert res.evidence_state == EvidenceState.INSUFFICIENT
    assert res.integrity.dropped_unknown_evidence_id >= 2


@pytest.mark.reasoning
def test_scenario_g_gaps_prevent_sufficient_state() -> None:
    """Scenario G: Gaps in package prevent model from falsely asserting SUFFICIENT."""
    clock = FrozenClock()
    id_gen = SequentialIdGenerator()
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T11:45:00.000000Z",
        window_end_utc="2026-08-28T12:00:00.000000Z",
        items=(
            RawEvidenceCandidate(
                kind=EvidenceKind.OBSERVED_METRIC,
                template_id="OBS_CPU",
                slots={"metric": "cpu", "value": "95"},
                occurred_at_utc="2026-08-28T11:50:00.000000Z",
                source_refs=("ref-cpu",),
                resolution_ok=True,
                capability_status="AVAILABLE",
                store_kind="metrics",
                store_id="m-1",
            ),
        ),
        gaps=(
            RawGapCandidate(gap_kind=GapKind.CAPABILITY_UNAVAILABLE, subject="proc_cpu", template_id="GAP_CAP", slots={}),
            RawGapCandidate(gap_kind=GapKind.NOT_RETAINED, subject="g1", template_id="GAP_1", slots={}),
            RawGapCandidate(gap_kind=GapKind.NOT_RETAINED, subject="g2", template_id="GAP_2", slots={}),
        ),
        max_correlation_score=11,
        recurrence_seen_count=4,
    )
    package = build_evidence_package(bundle, question_kind=QuestionKind.WHY_SLOW_NOW, config=ReasoningConfig(), clock=clock, id_generator=id_gen)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [{"statement": "Observed CPU.", "evidenceIds": ["ev-0001"]}],
        "correlations": [],
        "hypotheses": [],
        "conclusion": None,
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.missing_evidence) >= 3
    assert res.evidence_state == EvidenceState.INSUFFICIENT



@pytest.mark.reasoning
def test_scenario_h_forbidden_causal_language_dropped() -> None:
    """Scenario H: Model claim containing ungrounded causal word is dropped with language violation."""
    package = _build_pkg(multikind=True)
    raw_response = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [
            {"statement": "CPU spiked because worker.exe started", "evidenceIds": ["ev-0001"]},
            {"statement": "Valid observed metric without causal words.", "evidenceIds": ["ev-0001"]},
        ],
        "correlations": [],
        "hypotheses": [],
        "conclusion": None,
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })
    provider = RecordedProvider({package.fingerprint: raw_response})
    res = _run_pipeline(package, provider)

    assert len(res.claims) == 1
    assert "because" not in res.claims[0].statement
    assert res.integrity.dropped_language_violation == 1


@pytest.mark.actions
def test_scenario_i_action_default_deny_and_execution_lifecycle(clean_db: sqlite3.Connection, tmp_path: Path) -> None:
    """Scenario I: Action lifecycle enforces default-deny, proposal fingerprinting, and audit hash chain."""
    repo = ActionRepository(clean_db)
    clock = FrozenClock()
    cfg = ActionsConfig(enabled=True, output_dir=str(tmp_path / "out"))
    registry = ActionRegistry()
    executor = ActionExecutor(config=cfg, registry=registry)

    # 1. Action proposal creation
    proposal = ActionProposal(
        proposal_id="prop-scen-i",
        created_at_utc="2026-08-28T12:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "k-scen-i"},
        payload={"message": "Scenario I diagnostic message"},
        evidence_ids=("ev-0001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    fp = proposal_fingerprint(proposal)
    repo.insert_proposal(proposal, fingerprint=fp)

    # 2. Evaluate policy
    live_state = DefaultLiveState()
    decision = evaluate_policy(proposal, config=cfg, live_state=live_state, now_utc=clock.now_utc(), registry=registry)
    assert decision.allowed is True

    # 3. Issue approval
    approval = issue_approval(proposal, approver_identity="local_operator", now_utc=clock.now_utc())
    repo.insert_approval(approval)

    # Record proposal & approval in audit trail
    h0 = calculate_entry_hash(GENESIS_HASH, {"kind": "PROPOSAL", "id": proposal.proposal_id})
    repo.append_audit_entry(
        ActionAuditEntry(
            sequence=1,
            recorded_at_utc="2026-08-28T12:00:00.000000Z",
            entry_kind="PROPOSAL",
            proposal_id=proposal.proposal_id,
            approval_id=None,
            execution_id=None,
            decision="ALLOWED",
            reason="allowed",
            entry_data={"kind": "PROPOSAL", "id": proposal.proposal_id},
            prev_hash=GENESIS_HASH,
            entry_hash=h0,
        )
    )

    # 4. Execute action
    outcome = executor.execute_action(
        proposal=proposal,
        approval=approval,
        provided_token=approval.token,
        live_state=live_state,
        now_utc=clock.now_utc(),
    )
    assert outcome.success is True

    # Record execution in atomic repository transaction
    exec_rec = ActionExecutionRecord(
        execution_id="exec-scen-i",
        proposal_id=proposal.proposal_id,
        approval_id=approval.approval_id,
        started_at_utc="2026-08-28T12:00:00.000000Z",
        finished_at_utc="2026-08-28T12:00:01.000000Z",
        outcome="SUCCESS",
        failure_kind=None,
        failure_detail_template_id=None,
        detail=outcome.detail,
        output_path=outcome.output_path,
    )
    repo.consume_approval_and_record_execution(
        approval_id=approval.approval_id,
        consumed_at_utc="2026-08-28T12:00:01.000000Z",
        execution=exec_rec,
    )

    # 5. Verify approval is consumed
    consumed_approval = repo.get_approval_by_token(approval.token)
    assert consumed_approval is not None
    assert consumed_approval.consumed_at_utc is not None

    # 6. Re-execution with consumed token is rejected
    outcome_replay = executor.execute_action(
        proposal=proposal,
        approval=consumed_approval,
        provided_token=approval.token,
        live_state=live_state,
        now_utc=clock.now_utc(),
    )
    assert outcome_replay.success is False
    assert outcome_replay.failure_kind == "APPROVAL_CONSUMED"


@pytest.mark.reasoning
def test_scenario_j_recommendation_weak_evidence_investigate_only() -> None:
    """Scenario J: Weak evidence yields only INVESTIGATE recommendations, never SAFE_DIAGNOSTIC."""
    package = _build_pkg(all_gaps=True, capability_gap=True)
    recs = generate_recommendations(package, config=RecommendationsConfig(enabled=True))
    assert len(recs) >= 1
    for r in recs:
        assert r.risk_tier == RiskTier.INVESTIGATE

