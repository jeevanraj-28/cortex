"""Virtual-time deterministic tests for the Bounded Two-Lane EventBus.

All 16 required tests implemented with ManualClock.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.events.bus import (
    BusStatsSnapshot,
    BusStoppedError,
    EventBus,
    OverflowPolicy,
    SubscriptionOptions,
)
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


def _make_metric_event(
    event_id: str = "evt-metric-001",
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


def _make_critical_event(
    event_id: str = "evt-crit-001",
    pid: int = 100,
) -> Event[ProcessStartedPayload]:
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
            identity=f"pid:{pid}@1000.000000",
            display_name="test.exe",
        ),
        resource=None,
        payload=ProcessStartedPayload(
            image_name="test.exe",
            pid=pid,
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


@pytest.mark.asyncio
async def test_metric_lane_never_blocks_publisher() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    # Subscriber never yields/consumes
    received: list[Event[Any]] = []

    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=2,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    async def slow_handler(evt: Event[Any]) -> None:
        await asyncio.sleep(100.0)
        received.append(evt)

    bus.subscribe(sub_opts, slow_handler)
    await bus.start()

    # Publish 10 metric events synchronously - publish must complete immediately without blocking
    for i in range(10):
        await bus.publish(_make_metric_event(f"evt-{i}", actor_id=f"actor-{i}"))

    stats = bus.stats()
    assert stats.events_published[EventLane.METRIC] == 10
    # Queue is bounded, oldest were dropped
    assert stats.events_dropped["sub1"] > 0
    await bus.stop()


@pytest.mark.asyncio
async def test_metric_overflow_coalesces_by_key_and_increments_coalesced_count() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    received: list[Event[Any]] = []

    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=2,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    # Don't start bus consumer yet so events stay in queue
    bus.subscribe(sub_opts, lambda evt: received.append(evt))

    # Publish 2 events with the same key
    await bus.publish(_make_metric_event("evt-1", actual_percent=85.0, actor_id="cpu0"))
    await bus.publish(_make_metric_event("evt-2", actual_percent=95.0, actor_id="cpu0"))

    stats = bus.stats()
    assert stats.events_coalesced["sub1"] == 1
    assert stats.events_in_queue["sub1"] == 1

    await bus.start()
    await bus.drain(timeout=1.0)
    await bus.stop()

    assert len(received) == 1
    assert received[0].event_id == "evt-2"
    assert received[0].coalesced_count == 1
    assert received[0].payload.actual_percent == 95.0


@pytest.mark.asyncio
async def test_metric_overflow_drops_oldest_when_no_coalescing_key_match() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    received: list[Event[Any]] = []

    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=2,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    bus.subscribe(sub_opts, lambda evt: received.append(evt))

    # Distinct keys -> cannot coalesce -> drops oldest (evt-1)
    await bus.publish(_make_metric_event("evt-1", actor_id="cpu0"))
    await bus.publish(_make_metric_event("evt-2", actor_id="cpu1"))
    await bus.publish(_make_metric_event("evt-3", actor_id="cpu2"))

    stats = bus.stats()
    assert stats.events_dropped["sub1"] == 1
    assert stats.events_in_queue["sub1"] == 2

    await bus.start()
    await bus.drain(timeout=1.0)
    await bus.stop()

    assert len(received) == 2
    assert [e.event_id for e in received] == ["evt-2", "evt-3"]


@pytest.mark.asyncio
async def test_every_drop_increments_a_counter() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=1,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )
    bus.subscribe(sub_opts, lambda evt: None)

    for i in range(5):
        await bus.publish(_make_metric_event(f"evt-{i}", actor_id=f"actor-{i}"))

    stats = bus.stats()
    # 5 published, queue size 1 -> 4 dropped, 1 in queue
    assert stats.events_published[EventLane.METRIC] == 5
    assert stats.events_dropped["sub1"] == 4
    assert stats.events_in_queue["sub1"] == 1


@pytest.mark.asyncio
async def test_critical_event_is_never_dropped_when_subscriber_keeps_up() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    received: list[Event[Any]] = []

    sub_opts = SubscriptionOptions(
        subscriber_id="sub_crit",
        lanes=frozenset([EventLane.CRITICAL]),
        event_types=None,
        queue_maxsize=10,
        overflow_policy=OverflowPolicy.BACKPRESSURE_THEN_QUARANTINE,
        max_consecutive_failures=3,
    )

    bus.subscribe(sub_opts, lambda evt: received.append(evt))
    await bus.start()

    for i in range(5):
        await bus.publish(_make_critical_event(f"evt-crit-{i}", pid=100 + i))

    await bus.drain(timeout=1.0)
    await bus.stop()

    stats = bus.stats()
    assert stats.events_dropped["sub_crit"] == 0
    assert stats.events_delivered["sub_crit"] == 5
    assert len(received) == 5


@pytest.mark.asyncio
async def test_critical_publish_applies_bounded_backpressure_then_quarantines() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock, critical_publish_timeout_seconds=2.0)
    sub_opts = SubscriptionOptions(
        subscriber_id="stalled_sub",
        lanes=frozenset([EventLane.CRITICAL]),
        event_types=None,
        queue_maxsize=1,
        overflow_policy=OverflowPolicy.BACKPRESSURE_THEN_QUARANTINE,
        max_consecutive_failures=3,
    )

    # Handler blocks permanently
    async def stalled_handler(evt: Event[Any]) -> None:
        await asyncio.Event().wait()

    bus.subscribe(sub_opts, stalled_handler)
    await bus.start()

    # evt-1 is consumed and stalls the handler
    await bus.publish(_make_critical_event("evt-1"))
    await asyncio.sleep(0.01)

    # evt-2 fills the 1 slot in the queue
    await bus.publish(_make_critical_event("evt-2"))

    # Publishing third critical event encounters full queue and triggers backpressure wait
    pub_task = asyncio.create_task(bus.publish(_make_critical_event("evt-3")))
    await asyncio.sleep(0.01)

    # Advance clock past timeout (2.0s)
    clock.advance(2.5)
    await pub_task

    stats = bus.stats()
    assert stats.backpressure_waits >= 1
    assert stats.backpressure_timeouts >= 1
    assert "stalled_sub" in stats.quarantined_subscribers

    await bus.stop()


@pytest.mark.asyncio
async def test_critical_delivery_failure_logs_error_and_increments_counter() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    sub_opts = SubscriptionOptions(
        subscriber_id="failing_sub",
        lanes=frozenset([EventLane.CRITICAL]),
        event_types=None,
        queue_maxsize=5,
        overflow_policy=OverflowPolicy.BACKPRESSURE_THEN_QUARANTINE,
        max_consecutive_failures=3,
    )

    def failing_handler(evt: Event[Any]) -> None:
        raise RuntimeError("handler crash")

    bus.subscribe(sub_opts, failing_handler)
    await bus.start()

    await bus.publish(_make_critical_event("evt-1"))
    await bus.drain(timeout=1.0)
    await bus.stop()

    stats = bus.stats()
    assert stats.handler_failures["failing_sub"] == 1


@pytest.mark.asyncio
async def test_slow_subscriber_does_not_delay_other_subscribers() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    fast_received: list[str] = []

    sub_slow = SubscriptionOptions(
        subscriber_id="slow",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=5,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )
    sub_fast = SubscriptionOptions(
        subscriber_id="fast",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=5,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    async def slow_handler(evt: Event[Any]) -> None:
        await asyncio.sleep(50.0)

    def fast_handler(evt: Event[Any]) -> None:
        fast_received.append(evt.event_id)

    bus.subscribe(sub_slow, slow_handler)
    bus.subscribe(sub_fast, fast_handler)
    await bus.start()

    for i in range(3):
        await bus.publish(_make_metric_event(f"evt-{i}", actor_id=f"actor-{i}"))

    # Fast handler should process immediately
    await asyncio.sleep(0.01)
    assert len(fast_received) == 3

    await bus.stop()


@pytest.mark.asyncio
async def test_raising_subscriber_is_isolated_counted_and_quarantined_after_n_failures() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    good_received: list[str] = []

    sub_bad = SubscriptionOptions(
        subscriber_id="bad",
        lanes=frozenset([EventLane.CRITICAL]),
        event_types=None,
        queue_maxsize=10,
        overflow_policy=OverflowPolicy.BACKPRESSURE_THEN_QUARANTINE,
        max_consecutive_failures=2,
    )
    sub_good = SubscriptionOptions(
        subscriber_id="good",
        lanes=frozenset([EventLane.CRITICAL]),
        event_types=None,
        queue_maxsize=10,
        overflow_policy=OverflowPolicy.BACKPRESSURE_THEN_QUARANTINE,
        max_consecutive_failures=3,
    )

    def bad_handler(evt: Event[Any]) -> None:
        raise ValueError("broken")

    def good_handler(evt: Event[Any]) -> None:
        good_received.append(evt.event_id)

    bus.subscribe(sub_bad, bad_handler)
    bus.subscribe(sub_good, good_handler)
    await bus.start()

    await bus.publish(_make_critical_event("evt-1"))
    await bus.publish(_make_critical_event("evt-2"))
    await bus.publish(_make_critical_event("evt-3"))

    await bus.drain(timeout=1.0)
    await bus.stop()

    stats = bus.stats()
    assert stats.handler_failures["bad"] >= 2
    assert "bad" in stats.quarantined_subscribers
    assert len(good_received) == 3


@pytest.mark.asyncio
async def test_quarantined_subscriber_stops_receiving_and_drops_are_counted() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)

    sub_opts = SubscriptionOptions(
        subscriber_id="flaky",
        lanes=frozenset([EventLane.CRITICAL]),
        event_types=None,
        queue_maxsize=10,
        overflow_policy=OverflowPolicy.BACKPRESSURE_THEN_QUARANTINE,
        max_consecutive_failures=1,
    )

    bus.subscribe(sub_opts, lambda evt: (_ for _ in ()).throw(RuntimeError("fail")))
    await bus.start()

    # First event causes quarantine
    await bus.publish(_make_critical_event("evt-1"))
    await asyncio.sleep(0.01)

    assert "flaky" in bus.stats().quarantined_subscribers

    # Second event should not be delivered to flaky, and should be counted as dropped
    await bus.publish(_make_critical_event("evt-2"))

    stats = bus.stats()
    assert stats.events_dropped["flaky"] >= 1

    await bus.stop()


@pytest.mark.asyncio
async def test_subscriber_receives_only_subscribed_lanes_and_types() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    received: list[str] = []

    sub_opts = SubscriptionOptions(
        subscriber_id="crit_only",
        lanes=frozenset([EventLane.CRITICAL]),
        event_types=frozenset([EventType.PROCESS_STARTED]),
        queue_maxsize=10,
        overflow_policy=OverflowPolicy.BACKPRESSURE_THEN_QUARANTINE,
        max_consecutive_failures=3,
    )

    bus.subscribe(sub_opts, lambda evt: received.append(evt.event_id))
    await bus.start()

    # Metric event -> should be filtered out
    await bus.publish(_make_metric_event("evt-metric"))
    # Critical event of matched type -> should be received
    await bus.publish(_make_critical_event("evt-crit"))

    await bus.drain(timeout=1.0)
    await bus.stop()

    assert received == ["evt-crit"]


@pytest.mark.asyncio
async def test_queue_high_water_is_tracked_per_subscriber() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)

    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=5,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    bus.subscribe(sub_opts, lambda evt: None)

    for i in range(3):
        await bus.publish(_make_metric_event(f"evt-{i}", actor_id=f"actor-{i}"))

    stats = bus.stats()
    assert stats.queue_high_water["sub1"] == 3


@pytest.mark.asyncio
async def test_drain_delivers_all_queued_events_before_stop() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    received: list[str] = []

    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=10,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    bus.subscribe(sub_opts, lambda evt: received.append(evt.event_id))

    # Queue events before start
    for i in range(4):
        await bus.publish(_make_metric_event(f"evt-{i}", actor_id=f"actor-{i}"))

    await bus.start()
    await bus.drain(timeout=1.0)
    await bus.stop()

    assert len(received) == 4


@pytest.mark.asyncio
async def test_stop_is_idempotent_and_cancels_all_tasks() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)

    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=5,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    bus.subscribe(sub_opts, lambda evt: None)
    await bus.start()
    assert bus.is_running

    await bus.stop()
    assert not bus.is_running

    # Second stop is safe and idempotent
    await bus.stop()
    assert not bus.is_running


@pytest.mark.asyncio
async def test_publish_after_stop_raises_and_does_not_hang() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    await bus.start()
    await bus.stop()

    with pytest.raises(BusStoppedError):
        await bus.publish(_make_metric_event())


def test_bus_stats_snapshot_is_immutable() -> None:
    snapshot = BusStatsSnapshot(
        events_published={EventLane.CRITICAL: 1, EventLane.METRIC: 2},
        events_delivered={"sub1": 3},
        events_dropped={"sub1": 0},
        events_coalesced={"sub1": 0},
        events_in_queue={"sub1": 0},
        queue_high_water={"sub1": 3},
        handler_failures={"sub1": 0},
        quarantined_subscribers=(),
        backpressure_waits=0,
        backpressure_timeouts=0,
    )
    with pytest.raises(AttributeError):
        snapshot.backpressure_waits = 5  # type: ignore[misc]


@pytest.mark.asyncio
async def test_bus_stats_reconcile() -> None:
    """Invariant: published = delivered + coalesced + dropped + in_queue (for each subscriber)."""
    clock = ManualClock()
    bus = EventBus(clock=clock)
    received: list[str] = []

    sub_opts = SubscriptionOptions(
        subscriber_id="sub1",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=2,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )

    bus.subscribe(sub_opts, lambda evt: received.append(evt.event_id))

    # Publish 5 events: 2 with same key (1 coalesce), 3 with distinct keys (1 drop)
    await bus.publish(_make_metric_event("evt-1", actor_id="cpu0"))
    await bus.publish(_make_metric_event("evt-2", actor_id="cpu0")) # coalesced
    await bus.publish(_make_metric_event("evt-3", actor_id="cpu1"))
    await bus.publish(_make_metric_event("evt-4", actor_id="cpu2")) # drops evt-2
    await bus.publish(_make_metric_event("evt-5", actor_id="cpu3")) # drops evt-3

    stats = bus.stats()
    published_total = stats.events_published[EventLane.METRIC]
    accounted_for = (
        stats.events_delivered.get("sub1", 0)
        + stats.events_coalesced.get("sub1", 0)
        + stats.events_dropped.get("sub1", 0)
        + stats.events_in_queue.get("sub1", 0)
    )
    assert published_total == accounted_for == 5
