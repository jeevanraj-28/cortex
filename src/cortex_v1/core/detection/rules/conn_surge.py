"""Connection Surge detection rule (conn_surge.v1).

Detects rapid bursts of socket creations from a single process or system-wide.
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
from cortex_v1.core.events.payloads import NetworkConnectionOpenedPayload

__all__ = ["ConnectionSurgeRule"]


class ConnectionSurgeRule:
    """Detects rapid surges in network connection initiations."""

    rule_id: str = "conn_surge.v1"
    rule_version: str = "1.0.0"

    def __init__(self, threshold_count: int = 10, window_seconds: float = 5.0) -> None:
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
        conn_events = window.of_type(EventType.NETWORK_CONNECTION_OPENED)
        if not conn_events:
            return ()

        latest_mono = conn_events[-1].monotonic_ts
        cutoff_mono = latest_mono - self._window_seconds

        by_actor: dict[str, list[Event[Any]]] = defaultdict(list)
        for evt in conn_events:
            if evt.monotonic_ts >= cutoff_mono:
                actor_id = evt.actor.identity if evt.actor else "system:network"
                by_actor[actor_id].append(evt)

        detections: list[Detection] = []
        for actor_id, evts in by_actor.items():
            if len(evts) >= self._threshold:
                evidence = tuple(EvidenceRef(EvidenceKind.EVENT, e.event_id) for e in evts)
                evidence_ids = tuple(e.event_id for e in evts)
                scope_key = f"actor:{actor_id}"
                det_id = generate_rule_detection_id(self.rule_id, scope_key, now_utc, evidence_ids)

                attributed = any(
                    isinstance(e.payload, NetworkConnectionOpenedPayload) and e.payload.attribution_available
                    for e in evts
                )
                confidence = Confidence.HIGH if attributed else Confidence.LOW

                display_name = evts[0].actor.display_name if evts[0].actor else actor_id
                window_start = evts[0].occurred_at_utc
                window_end = evts[-1].occurred_at_utc

                summary = (
                    f"Connection surge: {len(evts)} network connections "
                    f"opened within {self._window_seconds:.1f}s by {display_name}."
                )

                limitations = (
                    "Attribution unavailable when socket PID is not resolved.",
                    "Connection payload does not inspect packet payload or protocol handshake.",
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
