"""Tests for ThresholdFlappingRule (flapping.v1).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import Confidence, Severity
from cortex_v1.core.detection.rules.flapping import ThresholdFlappingRule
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
from cortex_v1.core.events.payloads import CpuThresholdCrossedPayload


def _make_cpu_flapping_event(
    event_id: str,
    direction: str,
    mono: float,
    occurred_at: datetime,
) -> Event[Any]:
    return Event(
        event_id=event_id,
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=mono,
        source_observation_ids=("obs-001",),
        actor=ActorRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        resource=None,
        payload=CpuThresholdCrossedPayload(
            direction=direction,
            threshold_percent=85.0 if direction == "ENTERED" else 75.0,
            actual_percent=90.0 if direction == "ENTERED" else 70.0,
            consecutive_samples=2,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_rule_flapping_triggers_on_rapid_state_transitions() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = ThresholdFlappingRule(threshold_transitions=4, window_seconds=30.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # 4 transitions (ENTERED, EXITED, ENTERED, EXITED) within 20s
    directions = ["ENTERED", "EXITED", "ENTERED", "EXITED"]
    for i, direction in enumerate(directions):
        evt = _make_cpu_flapping_event(f"evt-flap-{i}", direction, 1000.0 + (i * 5.0), now)
        window.add(evt)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 1
    det = detections[0]
    assert det.rule_id == "flapping.v1"
    assert det.severity == Severity.LOW
    assert det.confidence == Confidence.HIGH
    assert det.scope_key == "flapping:cpu.threshold.crossed:system:cpu"
    assert len(det.evidence) == 4
    assert len(det.limitations) >= 1
