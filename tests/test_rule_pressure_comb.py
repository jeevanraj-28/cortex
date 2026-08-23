"""Tests for PressureCombinationRule (pressure_comb.v1).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import Confidence, Severity
from cortex_v1.core.detection.rules.pressure_comb import PressureCombinationRule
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
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    MemoryPressureChangedPayload,
)


def _make_cpu_entered_event(event_id: str, mono: float, occurred_at: datetime) -> Event[Any]:
    return Event(
        event_id=event_id,
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=mono,
        source_observation_ids=("obs-cpu-1",),
        actor=ActorRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        resource=None,
        payload=CpuThresholdCrossedPayload(
            direction="ENTERED",
            threshold_percent=85.0,
            actual_percent=92.0,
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


def _make_memory_pressure_event(event_id: str, mono: float, occurred_at: datetime) -> Event[Any]:
    return Event(
        event_id=event_id,
        event_type=EventType.MEMORY_PRESSURE_CHANGED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=mono,
        source_observation_ids=("obs-mem-1",),
        actor=ActorRef(kind=RefKind.SYSTEM, identity="system:memory", display_name="Memory"),
        resource=None,
        payload=MemoryPressureChangedPayload(
            previous_level="NORMAL",
            new_level="HIGH",
            available_bytes=500_000_000,
            total_bytes=8_000_000_000,
            available_percent=6.25,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_rule_pressure_comb_triggers_on_concurrent_cpu_and_memory() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer()
    rule = PressureCombinationRule(window_seconds=15.0)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    evt_cpu = _make_cpu_entered_event("evt-cpu-1", 1000.0, now)
    evt_mem = _make_memory_pressure_event("evt-mem-1", 1002.0, now)
    window.add(evt_cpu)
    window.add(evt_mem)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 1
    det = detections[0]
    assert det.rule_id == "pressure_comb.v1"
    assert det.severity == Severity.HIGH
    assert det.confidence == Confidence.HIGH
    assert det.scope_key == "system:multi_domain_pressure"
    assert len(det.evidence) == 2
    assert len(det.limitations) >= 1
