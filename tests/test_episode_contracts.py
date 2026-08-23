"""Tests for episode domain contracts, lifecycle invariants, and missing evidence validation."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.detection.contracts import Confidence
from cortex_v1.core.episodes.contracts import (
    CorrelationKey,
    CorrelationKind,
    Episode,
    EpisodeCloseReason,
    EpisodeState,
)
from cortex_v1.core.events.envelope import ActorRef, Completeness, RefKind


def _make_valid_episode(**kwargs) -> Episode:
    base = dict(
        episode_id="ep-test-001",
        episode_version=1,
        correlation_key=CorrelationKey(kind=CorrelationKind.ACTOR, identity="pid:100@1700000000.000000"),
        state=EpisodeState.OPEN,
        opened_at_utc=datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC),
        last_activity_at_utc=datetime(2026, 8, 23, 10, 1, 0, tzinfo=UTC),
        closed_at_utc=None,
        close_reason=None,
        merged_into_episode_id=None,
        continues_from_episode_id=None,
        primary_actor=ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="svc.exe"),
        actors=(
            ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="svc.exe"),
        ),
        event_ids=("evt-1", "evt-2"),
        event_ids_truncated=False,
        event_count=2,
        detection_ids=(),
        detection_count=0,
        completeness=Completeness.COMPLETE,
        confidence=Confidence.HIGH,
        summary="Test episode summary.",
        observed_effects=("cpu elevated",),
        missing_evidence=("activity between samples",),
        contrary_evidence=(),
    )
    base.update(kwargs)
    return Episode(**base)


def test_episode_rejects_empty_missing_evidence() -> None:
    with pytest.raises(ValueError, match="missing_evidence must have len >= 1"):
        _make_valid_episode(missing_evidence=())


def test_episode_rejects_open_state_with_a_close_reason() -> None:
    with pytest.raises(ValueError, match="open.*close_reason"):
        _make_valid_episode(
            state=EpisodeState.OPEN,
            close_reason=EpisodeCloseReason.QUIESCENCE,
        )


def test_episode_rejects_closed_state_without_closed_at_and_reason() -> None:
    # Closed without closed_at_utc
    with pytest.raises(ValueError, match="closed.*closed_at_utc"):
        _make_valid_episode(
            state=EpisodeState.CLOSED,
            closed_at_utc=None,
            close_reason=EpisodeCloseReason.QUIESCENCE,
        )

    # Closed without close_reason
    with pytest.raises(ValueError, match="closed.*close_reason"):
        _make_valid_episode(
            state=EpisodeState.CLOSED,
            closed_at_utc=datetime(2026, 8, 23, 10, 5, 0, tzinfo=UTC),
            close_reason=None,
        )


def test_episode_rejects_merged_state_without_merged_into_episode_id() -> None:
    with pytest.raises(ValueError, match="merged.*merged_into_episode_id"):
        _make_valid_episode(
            state=EpisodeState.MERGED,
            closed_at_utc=datetime(2026, 8, 23, 10, 5, 0, tzinfo=UTC),
            close_reason=EpisodeCloseReason.MERGED,
            merged_into_episode_id=None,
        )


def test_episode_rejects_event_count_less_than_len_event_ids() -> None:
    with pytest.raises(ValueError, match="event_count"):
        _make_valid_episode(
            event_ids=("evt-1", "evt-2", "evt-3"),
            event_count=2,
        )


def test_episode_event_count_is_exact_when_event_ids_is_truncated() -> None:
    # Valid truncated event list where total event_count exceeds retained event_ids
    ep = _make_valid_episode(
        event_ids=("evt-1", "evt-2"),
        event_ids_truncated=True,
        event_count=50,
    )
    assert ep.event_count == 50
    assert len(ep.event_ids) == 2
    assert ep.event_ids_truncated is True


def test_episode_actors_are_sorted_deterministically() -> None:
    actor_a = ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="a.exe")
    actor_b = ActorRef(kind=RefKind.PROCESS, identity="pid:200@1700000000.000000", display_name="b.exe")
    actor_sys = ActorRef(kind=RefKind.SYSTEM, identity="system:root", display_name="root")

    # Unsorted order must be rejected
    with pytest.raises(ValueError, match="actors.*sorted"):
        _make_valid_episode(actors=(actor_b, actor_a))

    # Correct sorted order must pass
    ep = _make_valid_episode(actors=(actor_a, actor_b, actor_sys))
    assert len(ep.actors) == 3


def test_episode_rejects_naive_datetimes_and_inverted_ranges() -> None:
    # Naive opened_at_utc
    with pytest.raises(ValueError, match="timezone-aware UTC"):
        _make_valid_episode(opened_at_utc=datetime(2026, 8, 23, 10, 0, 0))

    # Inverted last_activity before opened_at
    with pytest.raises(ValueError, match="last_activity_at_utc cannot precede opened_at_utc"):
        _make_valid_episode(
            opened_at_utc=datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC),
            last_activity_at_utc=datetime(2026, 8, 23, 9, 59, 0, tzinfo=UTC),
        )

    # Inverted closed_at before last_activity
    with pytest.raises(ValueError, match="closed_at_utc cannot precede"):
        _make_valid_episode(
            state=EpisodeState.CLOSED,
            opened_at_utc=datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC),
            last_activity_at_utc=datetime(2026, 8, 23, 10, 5, 0, tzinfo=UTC),
            closed_at_utc=datetime(2026, 8, 23, 10, 2, 0, tzinfo=UTC),
            close_reason=EpisodeCloseReason.QUIESCENCE,
        )
