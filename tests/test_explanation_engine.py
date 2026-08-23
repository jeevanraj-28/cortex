"""Tests for NullReasoner explanation engine assembly and determinism (§F.3).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.core.configuration import AppConfiguration, ExplanationConfig
from cortex_v1.presentation.contracts import (
    EpistemicLevel,
    Explanation,
    MissingReason,
)
from cortex_v1.presentation.explanation.engine import NullReasonerEngine
from cortex_v1.presentation.explanation.facts import RawFactCandidate
from cortex_v1.presentation.explanation.scope import RangeScope


def test_engine_is_deterministic_and_byte_identical() -> None:
    """Same inputs produce identical Explanation."""
    t0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 8, 23, 10, 15, 0, tzinfo=UTC)
    now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)

    config = AppConfiguration(
        explanation=ExplanationConfig(
            max_range_seconds=3600,
            context_padding_seconds=60,
            max_events=500,
            max_correlations=10,
            min_correlation_score=4,
            recurrence_lookback_seconds=604800,
        )
    )

    candidates = [
        RawFactCandidate(
            category=4,
            occurred_at_utc=datetime(2026, 8, 23, 10, 1, 0, tzinfo=UTC),
            item_id="ev-1",
            template_id="F_PROCESS_STARTED",
            slots=(("at_utc", "2026-08-23T10:01:00Z"), ("pid", "100")),
            evidence_refs=("ev-1",),
            actor_label="proc1",
            actor_pid=100,
            actor_start_time="2026-08-23T10:01:00Z",
            resource_id=None,
        ),
        RawFactCandidate(
            category=4,
            occurred_at_utc=datetime(2026, 8, 23, 10, 1, 2, tzinfo=UTC),
            item_id="ev-2",
            template_id="F_PROCESS_EXITED",
            slots=(
                ("at_utc", "2026-08-23T10:01:02Z"),
                ("pid", "100"),
                ("start_utc", "2026-08-23T10:01:00Z"),
            ),
            evidence_refs=("ev-2",),
            actor_label="proc1",
            actor_pid=100,
            actor_start_time="2026-08-23T10:01:00Z",
            resource_id=None,
        ),
    ]

    engine = NullReasonerEngine(config.explanation)

    exp1 = engine.explain_candidates(
        scope=RangeScope(from_utc=t0, to_utc=t1),
        candidates=candidates,
        earliest_retained_utc=t0,
        latest_retained_utc=t1,
        similar_count=1,
        now_utc=now,
    )
    exp2 = engine.explain_candidates(
        scope=RangeScope(from_utc=t0, to_utc=t1),
        candidates=candidates,
        earliest_retained_utc=t0,
        latest_retained_utc=t1,
        similar_count=1,
        now_utc=now,
    )

    assert isinstance(exp1, Explanation)
    assert exp1 == exp2
    assert exp1.explanation_id == exp2.explanation_id
    assert exp1.outcome_level != EpistemicLevel.CONCLUDED
    assert len(exp1.missing_evidence) >= 1


def test_missing_evidence_never_empty() -> None:
    """NullReasoner explanation always carries at least one missing evidence record."""
    t0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 8, 23, 10, 15, 0, tzinfo=UTC)
    now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)

    config = ExplanationConfig()
    engine = NullReasonerEngine(config)

    # Empty candidate list
    exp = engine.explain_candidates(
        scope=RangeScope(from_utc=t0, to_utc=t1),
        candidates=[],
        earliest_retained_utc=t0,
        latest_retained_utc=t1,
        similar_count=0,
        now_utc=now,
    )

    assert len(exp.missing_evidence) >= 1
    reasons = [r for _, r in exp.missing_evidence]
    assert any(isinstance(r, MissingReason) for r in reasons)
