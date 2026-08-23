"""Tests for fact extraction and ordering (§F.3.2).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.presentation.contracts import EpistemicLevel
from cortex_v1.presentation.explanation.facts import RawFactCandidate, extract_facts

_NOW = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)


def test_facts_are_totally_ordered_and_stable() -> None:
    """Facts are sorted by category, then (occurred_at_utc ASC, event_id ASC)."""
    t1 = datetime(2026, 8, 23, 10, 0, 10, tzinfo=UTC)
    t2 = datetime(2026, 8, 23, 10, 0, 5, tzinfo=UTC)

    candidates = [
        RawFactCandidate(
            category=4,  # process lifecycle
            occurred_at_utc=t1,
            item_id="ev-proc-2",
            template_id="F_PROCESS_EXITED",
            slots=(("at_utc", "10:00:10"), ("pid", "100"), ("start_utc", "09:00:00")),
            evidence_refs=("ev-proc-2",),
            actor_label="proc1",
            actor_pid=100,
            actor_start_time="09:00:00",
            resource_id=None,
        ),
        RawFactCandidate(
            category=4,  # process lifecycle
            occurred_at_utc=t2,
            item_id="ev-proc-1",
            template_id="F_PROCESS_STARTED",
            slots=(("at_utc", "10:00:05"), ("pid", "200")),
            evidence_refs=("ev-proc-1",),
            actor_label="proc2",
            actor_pid=200,
            actor_start_time="10:00:05",
            resource_id=None,
        ),
        RawFactCandidate(
            category=2,  # threshold crossings
            occurred_at_utc=t1,
            item_id="ev-thresh-1",
            template_id="F_CPU_ROSE",
            slots=(("from_pct", "20.0%"), ("samples", "5"), ("to_pct", "85.0%")),
            evidence_refs=("ev-thresh-1", "obs-1", "obs-2"),
            actor_label=None,  # attribution unavailable
            actor_pid=None,
            actor_start_time=None,
            resource_id="cpu",
        ),
    ]

    facts, missing_attributions = extract_facts(candidates)

    # 3 facts produced
    assert len(facts) == 3
    # Category 2 (threshold) appears before category 4 (process)
    assert facts[0].template_id == "F_CPU_ROSE"
    assert facts[0].level == EpistemicLevel.OBSERVED
    assert facts[0].actor_label is None

    # Within category 4, t2 (10:00:05) appears before t1 (10:00:10)
    assert facts[1].template_id == "F_PROCESS_STARTED"
    assert facts[2].template_id == "F_PROCESS_EXITED"

    # Missing attribution tracked
    assert len(missing_attributions) == 1
    assert missing_attributions[0] == "ev-thresh-1"


def test_every_fact_carries_evidence_refs() -> None:
    """Every generated Claim has non-empty evidence_refs."""
    candidates = [
        RawFactCandidate(
            category=1,
            occurred_at_utc=_NOW,
            item_id="cap-1",
            template_id="M_CAPABILITY_UNAVAILABLE",
            slots=(("capability", "gpu"), ("reason", "unsupported")),
            evidence_refs=("cap-probe-1",),
            actor_label=None,
            actor_pid=None,
            actor_start_time=None,
            resource_id=None,
        )
    ]
    facts, _ = extract_facts(candidates)
    assert len(facts) == 1
    assert len(facts[0].evidence_refs) >= 1
