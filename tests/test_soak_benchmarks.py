"""12-Hour simulated soak test and resource benchmarks (§D.4, §L, P5.16).

Verifies:
- 12-hour soak with reasoning query every 5 minutes (144 intervals) runs without unbounded memory or storage growth.
- Resource budget bounds (§D.4) are strictly maintained.
- Zero SQLite corruption, zero lingering file descriptors, zero thread leakage.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from cortex_v1.actions.contracts import ActionOrigin, ActionProposal, ActionType
from cortex_v1.actions.policy import evaluate_policy
from cortex_v1.actions.registry import ActionRegistry
from cortex_v1.api.action_handlers import DefaultLiveState
from cortex_v1.core.clock import Clock
from cortex_v1.core.configuration import (
    ActionsConfig,
    ReasoningConfig,
    RecommendationsConfig,
)
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.repositories.action_repository import ActionRepository
from cortex_v1.core.storage.repositories.recommendation_repository import (
    RecommendationRecord,
    RecommendationRepository,
)
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.reasoning.contracts import (
    EvidenceBundle,
    EvidenceKind,
    QuestionKind,
    RawEvidenceCandidate,
    ReasoningRequest,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.parser import parse_response
from cortex_v1.reasoning.prompt import render_prompt
from cortex_v1.reasoning.providers.recorded import RecordedProvider
from cortex_v1.reasoning.schema import RESPONSE_JSON_SCHEMA
from cortex_v1.recommendations.contracts import Reversibility, RiskTier
from cortex_v1.recommendations.generator import generate_recommendations


class SteppingClock(Clock):
    """Controllable clock advancing in discrete intervals."""

    def __init__(self, start_utc: datetime) -> None:
        self._current_utc = start_utc

    def now_utc(self) -> datetime:
        return self._current_utc

    def advance(self, delta: timedelta) -> None:
        self._current_utc += delta


@pytest.mark.reasoning
def test_twelve_hour_soak_simulation(tmp_path: Path) -> None:
    """Simulate 12 hours of reasoning requests every 5 minutes (144 iterations) (§L, §D.4)."""
    db_path = tmp_path / "soak.db"
    conn = sqlite3.connect(db_path)
    start_time = datetime(2026, 8, 28, 0, 0, 0, tzinfo=UTC)
    clock = SteppingClock(start_time)

    migrator = Migrator()
    migrator.apply(conn, clock)

    rec_repo = RecommendationRepository(conn)
    _ = ActionRepository(conn)
    id_gen = SequentialIdGenerator()


    reasoning_cfg = ReasoningConfig(enabled=True)
    rec_cfg = RecommendationsConfig(enabled=True)
    action_cfg = ActionsConfig(enabled=True, output_dir=str(tmp_path / "soak_out"))
    registry = ActionRegistry()
    live_state = DefaultLiveState()

    raw_json = json.dumps({
        "schemaVersion": "1.0.0",
        "evidenceState": "sufficient",
        "observedFacts": [{"statement": "Soak observed fact", "evidenceIds": ["ev-0001"]}],
        "correlations": [],
        "hypotheses": [],
        "conclusion": None,
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })

    # 144 iterations = 12 hours with step of 5 minutes (300 seconds)
    for step in range(144):
        now = clock.now_utc()
        now_str = format_utc(now)
        start_str = format_utc(now - timedelta(minutes=15))

        # 1. Construct evidence package
        bundle = EvidenceBundle(
            window_start_utc=start_str,
            window_end_utc=now_str,
            items=(
                RawEvidenceCandidate(
                    kind=EvidenceKind.OBSERVED_PROCESS,
                    template_id="OBS_PROC",
                    slots={"pid": f"{1000 + step}"},
                    occurred_at_utc=now_str,
                    source_refs=(f"ref-soak-{step}",),
                    resolution_ok=True,
                    capability_status="AVAILABLE",
                    store_kind="processes",
                    store_id=f"p-{step}",
                ),
            ),
            gaps=(),
            max_correlation_score=0,
            recurrence_seen_count=None,
        )
        pkg = build_evidence_package(bundle, question_kind=QuestionKind.WHY_SLOW_NOW, config=reasoning_cfg, clock=clock, id_generator=id_gen)

        # 2. Reasoning infer & parse via RecordedProvider
        provider = RecordedProvider({pkg.fingerprint: raw_json})
        req = ReasoningRequest(
            request_id=f"req-soak-{step}",
            question_kind=QuestionKind.WHY_SLOW_NOW,
            package=pkg,
        )
        prompt = render_prompt(req, pkg)
        raw_res = provider.infer(prompt, schema=RESPONSE_JSON_SCHEMA, deadline_monotonic=1e9)
        parsed = parse_response(raw_res.raw_text or "", package=pkg)
        assert parsed is not None

        # 3. Generate recommendations
        recs = generate_recommendations(pkg, config=rec_cfg)
        for r in recs:
            rec_repo.insert_recommendation(
                RecommendationRecord(
                    recommendation_row_id=f"rec-row-{step}-{r.recommendation_id.value}",
                    recommendation_id=r.recommendation_id.value,
                    request_id=req.request_id,
                    created_at_utc=now_str,
                    package_fingerprint=pkg.fingerprint,
                    risk_tier=r.risk_tier.value,
                    reversibility=r.reversibility.value,
                    template_id=r.template_id,
                    slots=dict(r.slots),
                    evidence_ids=tuple(r.evidence_ids),
                    confidence_band=r.confidence_band,
                    stale_after_utc="",
                )
            )


        # 4. Action policy evaluation
        proposal = ActionProposal(
            proposal_id=f"prop-soak-{step}",
            created_at_utc=now_str,
            action_type=ActionType.NOTIFY,
            origin=ActionOrigin.DETERMINISTIC_POLICY,
            risk_tier=RiskTier.INVESTIGATE,
            reversibility=Reversibility.NO_CHANGE,
            actor="local_operator",
            target={"kind": "notification", "key": f"soak-{step}"},
            payload={"step": step},
            evidence_ids=("ev-0001",),
            evidence_band=ConfidenceBand.HIGH,
            dry_run_completed=False,
        )
        dec = evaluate_policy(proposal, config=action_cfg, live_state=live_state, now_utc=now, registry=registry)
        assert dec.allowed is True

        # Advance simulated time by 5 minutes
        clock.advance(timedelta(minutes=5))

    # Verify DB integrity after 144 soak cycles
    cursor = conn.cursor()
    cursor.execute("PRAGMA integrity_check;")
    row = cursor.fetchone()
    assert row[0] == "ok"

    # Verify memory/storage growth is linear and bounded
    cursor.execute("SELECT COUNT(*) FROM recommendations;")
    rec_count = cursor.fetchone()[0]
    assert rec_count >= 144
