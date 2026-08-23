"""Tests for RapidProcessSpawnRule (rapid_spawn.v1).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import Confidence, Severity
from cortex_v1.core.detection.rules.rapid_spawn import RapidProcessSpawnRule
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
from cortex_v1.core.events.metric_series import MetricSeriesBuffer
from cortex_v1.core.events.payloads import ProcessStartedPayload


def _make_process_started_event(
    event_id: str,
    image_name: str,
    mono: float,
    occurred_at: datetime,
) -> Event[Any]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=mono,
        source_observation_ids=("obs-001",),
        actor=ActorRef(kind=RefKind.PROCESS, identity=f"proc:{image_name}", display_name=image_name),
        resource=None,
        payload=ProcessStartedPayload(
            image_name=image_name,
            pid=1000,
            create_time_epoch=mono,
            command_line=None,
            username="user",
            parent_pid=100,
            parent_create_time_epoch=None,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_rule_rapid_spawn_triggers_on_threshold() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = RapidProcessSpawnRule(threshold_count=5, window_seconds=10.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    for i in range(5):
        evt = _make_process_started_event(f"evt-{i}", "worker.exe", 1000.0 + i, now)
        window.add(evt)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 1
    det = detections[0]
    assert det.rule_id == "rapid_spawn.v1"
    assert det.severity == Severity.MEDIUM
    assert det.confidence == Confidence.MEDIUM
    assert det.scope_key == "image:worker.exe"
    assert len(det.evidence) == 5
    assert len(det.limitations) >= 1


def test_rule_rapid_spawn_ignores_unrelated_processes() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = RapidProcessSpawnRule(threshold_count=5, window_seconds=10.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # 3 worker.exe + 2 helper.exe -> neither reaches threshold 5
    for i in range(3):
        window.add(_make_process_started_event(f"evt-w-{i}", "worker.exe", 1000.0 + i, now))
    for i in range(2):
        window.add(_make_process_started_event(f"evt-h-{i}", "helper.exe", 1000.0 + i, now))

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 0
