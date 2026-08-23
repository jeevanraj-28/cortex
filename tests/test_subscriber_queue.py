"""Tests for _SubscriberQueue supporting coalescing, bounded capacity, and high-water tracking.
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    ProcessStartedPayload,
)
from cortex_v1.core.events.subscriber_queue import (
    PutOutcome,
    SubscriberQueue,
)


def _make_metric_event(
    event_id: str = "evt-001",
    actual_percent: float = 90.0,
    actor_id: str | None = None,
    coalesced_count: int = 0,
) -> Event[CpuThresholdCrossedPayload]:
    actor = (
        ActorRef(kind=RefKind.SYSTEM, identity=actor_id, display_name="CPU")
        if actor_id is not None
        else None
    )
    return Event(
        event_id=event_id,
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        observed_at_utc=datetime(2026, 8, 23, 12, 0, 1, tzinfo=UTC),
        monotonic_ts=1000.0,
        source_observation_ids=("obs-001",),
        actor=actor,
        resource=None,
        payload=CpuThresholdCrossedPayload(
            direction="ENTERED",
            threshold_percent=85.0,
            actual_percent=actual_percent,
            consecutive_samples=2,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=5.0,
            notes=(),
        ),
        coalesced_count=coalesced_count,
    )


def _make_critical_event(event_id: str = "evt-crit-001") -> Event[ProcessStartedPayload]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        observed_at_utc=datetime(2026, 8, 23, 12, 0, 1, tzinfo=UTC),
        monotonic_ts=1000.0,
        source_observation_ids=("obs-001",),
        actor=ActorRef(
            kind=RefKind.PROCESS,
            identity="pid:100@1000.000000",
            display_name="test.exe",
        ),
        resource=None,
        payload=ProcessStartedPayload(
            image_name="test.exe",
            pid=100,
            create_time_epoch=1000.0,
            command_line=None,
            username=None,
            parent_pid=None,
            parent_create_time_epoch=None,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=5.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_queue_accepts_under_capacity() -> None:
    queue = SubscriberQueue(maxsize=3)
    evt1 = _make_metric_event("evt-1")
    outcome, dropped_evt = queue.try_put_metric(evt1)
    assert outcome == PutOutcome.ACCEPTED
    assert dropped_evt is None
    assert queue.size == 1
    assert queue.high_water == 1


def test_queue_coalesces_by_matching_key() -> None:
    queue = SubscriberQueue(maxsize=2)
    evt1 = _make_metric_event("evt-1", actual_percent=90.0, actor_id="cpu0")
    evt2 = _make_metric_event("evt-2", actual_percent=95.0, actor_id="cpu0")

    outcome1, _ = queue.try_put_metric(evt1)
    assert outcome1 == PutOutcome.ACCEPTED

    # evt2 has same key (event_type, actor.identity, resource.identity) -> coalesced into existing slot
    outcome2, dropped_evt = queue.try_put_metric(evt2)
    assert outcome2 == PutOutcome.COALESCED
    assert dropped_evt is None
    assert queue.size == 1

    # Pop item and verify it has newer payload and incremented coalesced_count
    popped = queue.pop_nowait()
    assert popped is not None
    assert popped.event_id == "evt-2"
    assert popped.payload.actual_percent == 95.0
    assert popped.coalesced_count == 1


def test_queue_drops_oldest_when_no_coalescing_match() -> None:
    queue = SubscriberQueue(maxsize=2)
    evt1 = _make_metric_event("evt-1", actor_id="cpu0")
    evt2 = _make_metric_event("evt-2", actor_id="cpu1")
    evt3 = _make_metric_event("evt-3", actor_id="cpu2")

    queue.try_put_metric(evt1)
    queue.try_put_metric(evt2)

    # Queue full, evt3 has distinct key -> drops oldest (evt1)
    outcome3, dropped_evt = queue.try_put_metric(evt3)
    assert outcome3 == PutOutcome.DROPPED_OLDEST
    assert dropped_evt is not None
    assert dropped_evt.event_id == "evt-1"
    assert queue.size == 2

    # Remaining in queue should be evt2 and evt3
    first = queue.pop_nowait()
    second = queue.pop_nowait()
    assert first is not None and first.event_id == "evt-2"
    assert second is not None and second.event_id == "evt-3"
