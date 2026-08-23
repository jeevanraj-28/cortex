"""Rapid Process Spawn detection rule (rapid_spawn.v1).

Detects bursts of process creation for the same binary within a sliding time window.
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
from cortex_v1.core.events.payloads import ProcessStartedPayload

__all__ = ["RapidProcessSpawnRule"]


class RapidProcessSpawnRule:
    """Detects rapid process spawn bursts for the same executable."""

    rule_id: str = "rapid_spawn.v1"
    rule_version: str = "1.0.0"

    def __init__(self, threshold_count: int = 5, window_seconds: float = 10.0) -> None:
        if threshold_count <= 0:
            raise ValueError(f"threshold_count must be > 0, got {threshold_count}")
        if window_seconds <= 0.0:
            raise ValueError(f"window_seconds must be > 0.0, got {window_seconds}")
        self._threshold: int = threshold_count
        self._window_seconds: float = window_seconds

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        started_events = window.of_type(EventType.PROCESS_STARTED)
        if not started_events:
            return ()

        latest_mono = started_events[-1].monotonic_ts
        cutoff_mono = latest_mono - self._window_seconds

        by_image: dict[str, list[Event[Any]]] = defaultdict(list)
        for evt in started_events:
            if evt.monotonic_ts >= cutoff_mono and isinstance(evt.payload, ProcessStartedPayload):
                image_name = evt.payload.image_name or "unknown"
                by_image[image_name].append(evt)

        detections: list[Detection] = []
        for image_name, evts in by_image.items():
            if len(evts) >= self._threshold:
                evidence = tuple(EvidenceRef(EvidenceKind.EVENT, e.event_id) for e in evts)
                evidence_ids = tuple(e.event_id for e in evts)
                scope_key = f"image:{image_name}"
                det_id = generate_rule_detection_id(self.rule_id, scope_key, now_utc, evidence_ids)
                confidence = Confidence.HIGH if len(evts) >= (self._threshold * 2) else Confidence.MEDIUM

                window_start = evts[0].occurred_at_utc
                window_end = evts[-1].occurred_at_utc

                summary = (
                    f"Rapid process spawn: {len(evts)} instances of '{image_name}' "
                    f"started within {self._window_seconds:.1f}s."
                )

                limitations = (
                    "Does not observe process arguments or child intent.",
                    "Short process lifespans may be normal for compilers or build tools.",
                )

                det = Detection(
                    detection_id=det_id,
                    rule_id=self.rule_id,
                    rule_version=self.rule_version,
                    scope_key=scope_key,
                    detected_at_utc=now_utc,
                    window_start_utc=min(window_start, window_end),
                    window_end_utc=max(window_start, window_end),
                    severity=Severity.MEDIUM,
                    confidence=confidence,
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
