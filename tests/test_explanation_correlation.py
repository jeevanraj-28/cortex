"""Tests for integer correlation scoring and candidate pair derivation (§F.3.3, §F.4).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.presentation.contracts import Claim, EpistemicLevel
from cortex_v1.presentation.explanation.correlation import (
    CorrelatableFact,
    correlate_facts,
    score_correlation_pair,
)

_NOW = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)


def test_correlation_scores_are_integers() -> None:
    """Assertion that score is int and strictly within 0..12."""
    t0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 8, 23, 10, 0, 2, tzinfo=UTC)

    f1 = CorrelatableFact(
        claim=Claim(
            claim_id="fact-1",
            level=EpistemicLevel.OBSERVED,
            template_id="F_CPU_ROSE",
            slots=(),
            evidence_refs=("ev-1",),
            relation=None,
            alternatives=(),
            score=0,
            actor_label="proc1",
        ),
        occurred_at_utc=t0,
        actor_pid=100,
        actor_start_time="09:00:00",
        resource_id=None,
    )
    f2 = CorrelatableFact(
        claim=Claim(
            claim_id="fact-2",
            level=EpistemicLevel.OBSERVED,
            template_id="F_PROCESS_EXITED",
            slots=(),
            evidence_refs=("ev-2",),
            relation=None,
            alternatives=(),
            score=0,
            actor_label="proc1",
        ),
        occurred_at_utc=t1,
        actor_pid=100,
        actor_start_time="09:00:00",
        resource_id=None,
    )

    score, relation = score_correlation_pair(
        f1, f2, recurrence_count=3, window_adequate=True
    )
    assert isinstance(score, int)
    assert 0 <= score <= 12
    # Temporal (<=2s -> 3) + Actor identity (3) + Direction (gap 2s >= 1s -> 2) + Recurrence (>=3 -> 3) + Data quality (1) = 12
    assert score == 12
    assert relation == "precedes"


def test_correlation_score_table_boundaries() -> None:
    """Test boundary scoring for temporal proximity (2s, 10s, 60s, >60s)."""
    t0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)

    def make_fact(t: datetime) -> CorrelatableFact:
        return CorrelatableFact(
            claim=Claim(
                claim_id=f"fact-{t.timestamp()}",
                level=EpistemicLevel.OBSERVED,
                template_id="F_PROCESS_EXITED",
                slots=(),
                evidence_refs=("ev-1",),
                relation=None,
                alternatives=(),
                score=0,
                actor_label="p",
            ),
            occurred_at_utc=t,
            actor_pid=100,
            actor_start_time="09:00:00",
            resource_id=None,
        )

    f0 = make_fact(t0)

    # 2s apart -> temporal 3
    s2, _ = score_correlation_pair(f0, make_fact(datetime(2026, 8, 23, 10, 0, 2, tzinfo=UTC)))
    # 10s apart -> temporal 2
    s10, _ = score_correlation_pair(f0, make_fact(datetime(2026, 8, 23, 10, 0, 10, tzinfo=UTC)))
    # 60s apart -> temporal 1
    s60, _ = score_correlation_pair(f0, make_fact(datetime(2026, 8, 23, 10, 1, 0, tzinfo=UTC)))
    # 61s apart -> temporal 0
    s61, _ = score_correlation_pair(f0, make_fact(datetime(2026, 8, 23, 10, 1, 1, tzinfo=UTC)))

    # Temporal points difference:
    assert s2 - s10 == 1
    assert s10 - s60 == 1
    assert s60 - s61 == 1


def test_correlation_requires_identity_or_resource_overlap() -> None:
    """Two unrelated actors at the exact same second do NOT correlate (score 0, discarded)."""
    t = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)

    f1 = CorrelatableFact(
        claim=Claim(
            claim_id="fact-1",
            level=EpistemicLevel.OBSERVED,
            template_id="F_CPU_ROSE",
            slots=(),
            evidence_refs=("ev-1",),
            relation=None,
            alternatives=(),
            score=0,
            actor_label="proc1",
        ),
        occurred_at_utc=t,
        actor_pid=100,
        actor_start_time="09:00:00",
        resource_id=None,
    )
    f2 = CorrelatableFact(
        claim=Claim(
            claim_id="fact-2",
            level=EpistemicLevel.OBSERVED,
            template_id="F_CPU_ROSE",
            slots=(),
            evidence_refs=("ev-2",),
            relation=None,
            alternatives=(),
            score=0,
            actor_label="proc2",
        ),
        occurred_at_utc=t,
        actor_pid=200,
        actor_start_time="09:30:00",
        resource_id=None,
    )

    score, _ = score_correlation_pair(f1, f2)
    assert score == 0

    correlations = correlate_facts([f1, f2], min_score=4, max_correlations=10)
    assert len(correlations) == 0
