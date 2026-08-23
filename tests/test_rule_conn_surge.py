"""Tests for ConnectionSurgeRule (conn_surge.v1).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import Confidence, Severity
from cortex_v1.core.detection.rules.conn_surge import ConnectionSurgeRule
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
from cortex_v1.core.events.payloads import NetworkConnectionOpenedPayload


def _make_conn_opened_event(
    event_id: str,
    actor_id: str,
    attributed: bool,
    mono: float,
    occurred_at: datetime,
) -> Event[Any]:
    actor = (
        ActorRef(kind=RefKind.PROCESS, identity=actor_id, display_name="app.exe")
        if attributed
        else ActorRef(kind=RefKind.SYSTEM, identity="system:network", display_name="Network")
    )
    return Event(
        event_id=event_id,
        event_type=EventType.NETWORK_CONNECTION_OPENED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=mono,
        source_observation_ids=("obs-001",),
        actor=actor,
        resource=None,
        payload=NetworkConnectionOpenedPayload(
            family="AF_INET",
            kind="SOCK_STREAM",
            local_endpoint="127.0.0.1:5000",
            remote_endpoint="127.0.0.1:8080",
            pid=1234 if attributed else None,
            create_time_epoch=mono if attributed else None,
            image_name="app.exe" if attributed else None,
            attribution_available=attributed,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_rule_conn_surge_triggers_on_rapid_connections() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = ConnectionSurgeRule(threshold_count=10, window_seconds=5.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    for i in range(10):
        evt = _make_conn_opened_event(f"evt-c-{i}", "pid:1234", True, 1000.0 + (i * 0.2), now)
        window.add(evt)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 1
    det = detections[0]
    assert det.rule_id == "conn_surge.v1"
    assert det.severity == Severity.MEDIUM
    assert det.confidence == Confidence.HIGH  # attributed
    assert det.scope_key == "actor:pid:1234"
    assert len(det.evidence) == 10
    assert len(det.limitations) >= 1


def test_rule_conn_surge_confidence_reflects_attribution() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = ConnectionSurgeRule(threshold_count=5, window_seconds=5.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # 5 unattributed connections
    for i in range(5):
        evt = _make_conn_opened_event(f"evt-unattr-{i}", "system:network", False, 1000.0 + (i * 0.2), now)
        window.add(evt)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 1
    det = detections[0]
    assert det.confidence == Confidence.LOW  # unattributed -> LOW confidence
