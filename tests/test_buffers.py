"""Tests for EventRingBuffer and DetectionRingBuffer bounded capacity and query filtering.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.events.buffers import DetectionRingBuffer, EventRingBuffer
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


def _make_metric_event(event_id: str) -> Event[Any]:
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    return Event(
        event_id=event_id,
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-1",),
        actor=ActorRef(RefKind.SYSTEM, "cpu", "CPU"),
        resource=None,
        payload=CpuThresholdCrossedPayload("ENTERED", 85.0, 90.0, 2),
        quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
        coalesced_count=0,
    )


def _make_critical_event(event_id: str) -> Event[Any]:
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-1",),
        actor=ActorRef(RefKind.PROCESS, "proc:app.exe", "app.exe"),
        resource=None,
        payload=ProcessStartedPayload("app.exe", 100, 1000.0, None, "u", 1, None),
        quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
        coalesced_count=0,
    )


def _make_detection(det_id: str, severity: Severity = Severity.HIGH) -> Detection:
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    return Detection(
        detection_id=det_id,
        rule_id="spike.v1",
        rule_version="1.0.0",
        scope_key="system:cpu",
        detected_at_utc=now,
        window_start_utc=now,
        window_end_utc=now,
        severity=severity,
        confidence=Confidence.HIGH,
        summary="Test detection summary",
        evidence=(EvidenceRef(EvidenceKind.OBSERVATION, "obs-1"),),
        evidence_truncated=False,
        limitations=("Test limitation",),
        recurrence_count=1,
        first_seen_utc=now,
        last_seen_utc=now,
    )


def test_event_ring_buffer_bounds_and_queries() -> None:
    buf = EventRingBuffer(max_events=3)
    buf.append(_make_critical_event("e1"))
    buf.append(_make_metric_event("e2"))
    buf.append(_make_metric_event("e3"))
    buf.append(_make_critical_event("e4"))

    all_evts = buf.recent()
    assert len(all_evts) == 3
    assert [e.event_id for e in all_evts] == ["e2", "e3", "e4"]

    critical_evts = buf.recent(lane=EventLane.CRITICAL)
    assert len(critical_evts) == 1
    assert critical_evts[0].event_id == "e4"


def test_detection_ring_buffer_bounds_and_queries() -> None:
    buf = DetectionRingBuffer(max_detections=3)
    buf.append(_make_detection("d1", Severity.LOW))
    buf.append(_make_detection("d2", Severity.HIGH))
    buf.append(_make_detection("d3", Severity.HIGH))
    buf.append(_make_detection("d4", Severity.MEDIUM))

    all_dets = buf.recent()
    assert len(all_dets) == 3
    assert [d.detection_id for d in all_dets] == ["d2", "d3", "d4"]

    high_dets = buf.recent(severity=Severity.HIGH)
    assert len(high_dets) == 2
    assert [d.detection_id for d in high_dets] == ["d2", "d3"]
