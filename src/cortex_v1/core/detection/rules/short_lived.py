"""Short-Lived Process Storm detection rule (short_lived.v1).

Detects bursts of processes terminating rapidly after creation (e.g. crash loops or script storms).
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
from cortex_v1.core.events.payloads import ProcessExitedPayload

__all__ = ["ShortLivedProcessStormRule"]


class ShortLivedProcessStormRule:
    """Detects repeated short-lived process executions terminating within seconds."""

    rule_id: str = "short_lived.v1"
    rule_version: str = "1.0.0"

    def __init__(
        self,
        threshold_count: int = 5,
        max_lifetime_seconds: float = 2.0,
        window_seconds: float = 10.0,
    ) -> None:
        if threshold_count <= 0:
            raise ValueError(f"threshold_count must be > 0, got {threshold_count}")
        if max_lifetime_seconds <= 0.0:
            raise ValueError(f"max_lifetime_seconds must be > 0.0, got {max_lifetime_seconds}")
        if window_seconds <= 0.0:
            raise ValueError(f"window_seconds must be > 0.0, got {window_seconds}")
        self._threshold: int = threshold_count
        self._max_lifetime: float = max_lifetime_seconds
        self._window_seconds: float = window_seconds

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        exited_events = window.of_type(EventType.PROCESS_EXITED)
        if not exited_events:
            return ()

        latest_mono = exited_events[-1].monotonic_ts
        cutoff_mono = latest_mono - self._window_seconds

        by_image: dict[str, list[Event[Any]]] = defaultdict(list)
        for evt in exited_events:
            if (
                evt.monotonic_ts >= cutoff_mono
                and isinstance(evt.payload, ProcessExitedPayload)
                and evt.payload.observed_lifetime_seconds <= self._max_lifetime
            ):
                image_name = evt.payload.image_name or "unknown"
                by_image[image_name].append(evt)

        detections: list[Detection] = []
        for image_name, evts in by_image.items():
            if len(evts) >= self._threshold:
                evidence = tuple(EvidenceRef(EvidenceKind.EVENT, e.event_id) for e in evts)
                evidence_ids = tuple(e.event_id for e in evts)
                scope_key = f"image:{image_name}"
                det_id = generate_rule_detection_id(self.rule_id, scope_key, now_utc, evidence_ids)

                window_start = evts[0].occurred_at_utc
                window_end = evts[-1].occurred_at_utc

                summary = (
                    f"Short-lived process storm: {len(evts)} '{image_name}' "
                    f"processes exited within {self._max_lifetime:.1f}s."
                )

                limitations = (
                    "Exit codes are not observable for non-child processes.",
                    "Burst execution may be normal batch activity.",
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
                    confidence=Confidence.MEDIUM,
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
