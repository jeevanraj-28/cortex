"""Threshold Flapping detection rule (flapping.v1).

Detects rapid oscillatory state transitions around operational thresholds.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.detection.rules.base import generate_rule_detection_id
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.envelope import Event, EventType
from cortex_v1.core.events.metric_series import MetricSeriesBuffer

__all__ = ["ThresholdFlappingRule"]

_FLAPPING_TYPES = frozenset([
    EventType.CPU_THRESHOLD_CROSSED,
    EventType.MEMORY_PRESSURE_CHANGED,
    EventType.DISK_ACTIVITY_CHANGED,
])


class ThresholdFlappingRule:
    """Detects repeated state transitions on thresholds within a sliding interval."""

    rule_id: str = "flapping.v1"
    rule_version: str = "1.0.0"

    def __init__(self, threshold_transitions: int = 4, window_seconds: float = 30.0) -> None:
        if threshold_transitions <= 0:
            raise ValueError(f"threshold_transitions must be > 0, got {threshold_transitions}")
        if window_seconds <= 0.0:
            raise ValueError(f"window_seconds must be > 0.0, got {window_seconds}")
        self._threshold: int = threshold_transitions
        self._window_seconds: float = window_seconds

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        all_events = window.events()
        if not all_events:
            return ()

        latest_mono = all_events[-1].monotonic_ts
        cutoff_mono = latest_mono - self._window_seconds

        by_entity: dict[tuple[EventType, str], list[Event[Any]]] = defaultdict(list)
        for evt in all_events:
            if evt.event_type in _FLAPPING_TYPES and evt.monotonic_ts >= cutoff_mono:
                target_id = (
                    evt.actor.identity
                    if evt.actor
                    else (evt.resource.identity if evt.resource else "system")
                )
                by_entity[(evt.event_type, target_id)].append(evt)

        detections: list[Detection] = []
        for (evt_type, target_id), evts in by_entity.items():
            if len(evts) >= self._threshold:
                evidence = tuple(EvidenceRef(EvidenceKind.EVENT, e.event_id) for e in evts)
                evidence_ids = tuple(e.event_id for e in evts)
                scope_key = f"flapping:{evt_type.value}:{target_id}"
                det_id = generate_rule_detection_id(self.rule_id, scope_key, now_utc, evidence_ids)

                window_start = evts[0].occurred_at_utc
                window_end = evts[-1].occurred_at_utc

                summary = (
                    f"Threshold flapping: {len(evts)} state transitions "
                    f"observed on '{target_id}' within {self._window_seconds:.1f}s."
                )

                limitations = (
                    "Indicates boundary oscillation near configured threshold.",
                    "Does not identify underlying workload causing oscillation.",
                )

                det = Detection(
                    detection_id=det_id,
                    rule_id=self.rule_id,
                    rule_version=self.rule_version,
                    scope_key=scope_key,
                    detected_at_utc=now_utc,
                    window_start_utc=min(window_start, window_end),
                    window_end_utc=max(window_start, window_end),
                    severity=Severity.LOW,
                    confidence=Confidence.HIGH,
                    summary=summary,
                    evidence=evidence,
                    evidence_truncated=False,
                    limitations=limitations,
                    recurrence_count=1,
                    first_seen_utc=min(window_start, window_end),
                    last_seen_utc=max(window_start, window_end),
                )
                detections.append(det)

        return tuple(detections)
