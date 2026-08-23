"""Tests for ShortLivedProcessStormRule (short_lived.v1).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import Confidence, Severity
from cortex_v1.core.detection.rules.short_lived import ShortLivedProcessStormRule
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
from cortex_v1.core.events.payloads import ProcessExitedPayload


def _make_process_exited_event(
    event_id: str,
    image_name: str,
    lifetime: float,
    mono: float,
    occurred_at: datetime,
) -> Event[Any]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_EXITED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=mono,
        source_observation_ids=("obs-001",),
        actor=ActorRef(kind=RefKind.PROCESS, identity=f"proc:{image_name}", display_name=image_name),
        resource=None,
        payload=ProcessExitedPayload(
            image_name=image_name,
            pid=1000,
            create_time_epoch=mono - lifetime,
            exit_code=None,
            exit_code_availability="NOT_OBSERVABLE",
            observed_lifetime_seconds=lifetime,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_rule_short_lived_triggers_on_rapid_exits() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = ShortLivedProcessStormRule(threshold_count=5, max_lifetime_seconds=2.0, window_seconds=10.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    for i in range(5):
        evt = _make_process_exited_event(f"evt-exit-{i}", "crash.exe", 0.5, 1000.0 + i, now)
        window.add(evt)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 1
    det = detections[0]
    assert det.rule_id == "short_lived.v1"
    assert det.severity == Severity.MEDIUM
    assert det.confidence == Confidence.MEDIUM
    assert det.scope_key == "image:crash.exe"
    assert len(det.evidence) == 5
    assert len(det.limitations) >= 1


def test_rule_short_lived_ignores_long_running_exits() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = ShortLivedProcessStormRule(threshold_count=5, max_lifetime_seconds=2.0, window_seconds=10.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # 5 exits but each ran for 60s (> 2.0s max_lifetime)
    for i in range(5):
        evt = _make_process_exited_event(f"evt-exit-{i}", "server.exe", 60.0, 1000.0 + i, now)
        window.add(evt)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 0
