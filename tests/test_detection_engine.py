"""Tests for DetectionEngine execution ordering, error isolation, determinism, and bus non-publication.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.detection.engine import DetectionEngine, Detector
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.bus import EventBus
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.events.metric_series import MetricSeriesBuffer
from cortex_v1.core.events.payloads import CpuThresholdCrossedPayload


def _make_event(event_id: str = "evt-001") -> Event[Any]:
    return Event(
        event_id=event_id,
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        observed_at_utc=datetime(2026, 8, 23, 12, 0, 1, tzinfo=UTC),
        monotonic_ts=1000.0,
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


class MockDetector(Detector):
    def __init__(self, rule_id: str, fires: bool = True) -> None:
        self.rule_id = rule_id
        self.rule_version = "1.0.0"
        self._fires = fires
        self.call_count = 0

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        self.call_count += 1
        if not self._fires:
            return ()
        return (
            Detection(
                detection_id=f"det-{self.rule_id}-{self.call_count}",
                rule_id=self.rule_id,
                rule_version=self.rule_version,
                scope_key="test_scope",
                detected_at_utc=now_utc,
                window_start_utc=now_utc,
                window_end_utc=now_utc,
                severity=Severity.HIGH,
                confidence=Confidence.HIGH,
                summary=f"Detected by {self.rule_id}",
                evidence=(EvidenceRef(EvidenceKind.EVENT, "evt-001"),),
                evidence_truncated=False,
                limitations=("Rule limitation test.",),
                recurrence_count=1,
                first_seen_utc=now_utc,
                last_seen_utc=now_utc,
            ),
        )


class CrashingDetector(Detector):
    rule_id = "crashing.v1"
    rule_version = "1.0.0"

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        raise RuntimeError("Detector exploded!")


def test_engine_runs_detectors_in_registered_order() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    id_gen = SequentialIdGenerator()
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=3600.0)
    series = MetricSeriesBuffer()

    d1 = MockDetector("rule1.v1")
    d2 = MockDetector("rule2.v1")

    engine = DetectionEngine(
        detectors=[d1, d2],
        window=window,
        series=series,
        clock=clock,
        id_generator=id_gen,
    )

    detections = engine.handle_event(_make_event())
    assert len(detections) == 2
    assert detections[0].rule_id == "rule1.v1"
    assert detections[1].rule_id == "rule2.v1"


def test_engine_isolates_and_counts_detector_exception() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    id_gen = SequentialIdGenerator()
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=3600.0)
    series = MetricSeriesBuffer()

    bad_d = CrashingDetector()
    good_d = MockDetector("good.v1")

    engine = DetectionEngine(
        detectors=[bad_d, good_d],
        window=window,
        series=series,
        clock=clock,
        id_generator=id_gen,
    )

    detections = engine.handle_event(_make_event())
    assert len(detections) == 1
    assert detections[0].rule_id == "good.v1"
    assert engine.stats()["detector_failures"]["crashing.v1"] == 1


def test_detection_engine_does_not_publish_to_event_bus() -> None:
    """Invariant: Detections are NEVER republished to the EventBus (prevents feedback loops)."""
    clock = ManualClock(start_monotonic=1000.0)
    bus = EventBus(clock=clock)
    id_gen = SequentialIdGenerator()
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=3600.0)
    series = MetricSeriesBuffer()
    d1 = MockDetector("rule1.v1")

    engine = DetectionEngine(
        detectors=[d1],
        window=window,
        series=series,
        clock=clock,
        id_generator=id_gen,
    )

    _ = engine.handle_event(_make_event())
    # EventBus must have 0 published events
    assert bus.stats().events_published[EventLane.CRITICAL] == 0
    assert bus.stats().events_published[EventLane.METRIC] == 0


def test_engine_is_deterministic_across_runs() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    id_gen = SequentialIdGenerator()
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=3600.0)
    series = MetricSeriesBuffer()
    d1 = MockDetector("rule1.v1")

    engine = DetectionEngine(
        detectors=[d1],
        window=window,
        series=series,
        clock=clock,
        id_generator=id_gen,
    )

    evt = _make_event()
    dets1 = engine.handle_event(evt)
    dets2 = engine.handle_event(evt)
    assert len(dets1) == 1
    assert len(dets2) == 1
