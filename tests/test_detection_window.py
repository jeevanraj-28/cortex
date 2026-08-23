"""Tests for EventWindow eviction by count, eviction by age, and insertion order preservation.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.payloads import CpuThresholdCrossedPayload


def _make_event(event_id: str, mono: float, event_type: EventType = EventType.CPU_THRESHOLD_CROSSED) -> Event[Any]:
    return Event(
        event_id=event_id,
        event_type=event_type,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        observed_at_utc=datetime(2026, 8, 23, 12, 0, 1, tzinfo=UTC),
        monotonic_ts=mono,
        source_observation_ids=("obs-001",),
        actor=ActorRef(kind=RefKind.SYSTEM, identity="cpu", display_name="CPU"),
        resource=None,
        payload=CpuThresholdCrossedPayload(
            direction="ENTERED",
            threshold_percent=85.0,
            actual_percent=90.0,
            consecutive_samples=2,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=5.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_event_window_evicts_by_max_count() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=3, max_age_seconds=3600.0)

    for i in range(5):
        window.add(_make_event(f"evt-{i}", 1000.0 + i))

    events = window.events()
    assert len(events) == 3
    assert [e.event_id for e in events] == ["evt-2", "evt-3", "evt-4"]
    assert window.stats()["count_evictions"] == 2


def test_event_window_evicts_by_max_age() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=10.0)

    window.add(_make_event("evt-old", 1000.0))
    window.add(_make_event("evt-new", 1008.0))

    # Advance clock to 1012.0 -> evt-old (1000.0) is 12s old (> 10s max age)
    clock.advance(12.0)
    window.add(_make_event("evt-latest", 1012.0))

    events = window.events()
    assert len(events) == 2
    assert [e.event_id for e in events] == ["evt-new", "evt-latest"]
    assert window.stats()["age_evictions"] == 1


def test_event_window_preserves_insertion_order() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=10, max_age_seconds=100.0)

    ids = [f"evt-{i}" for i in range(5)]
    for eid in ids:
        window.add(_make_event(eid, 1000.0))

    assert [e.event_id for e in window.events()] == ids
