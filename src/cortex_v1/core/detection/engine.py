"""Deterministic evaluation engine coordinating detectors over the event window.

Enforces execution order, catches and isolates rule crashes, and guarantees no feedback loops.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Protocol

from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.detection.contracts import Detection
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.envelope import Event
from cortex_v1.core.events.ids import IdGenerator
from cortex_v1.core.events.metric_series import MetricSeriesBuffer

logger = logging.getLogger("cortex.detection.engine")

__all__ = [
    "Detector",
    "DetectionSuppressor",
    "DetectionEngine",
]


class Detector(Protocol):
    """Protocol for transparent, deterministic detection rules."""

    rule_id: str
    rule_version: str

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        """Evaluate recent window and metric series, returning zero or more detections."""
        ...


class DetectionSuppressor(Protocol):
    """Protocol for alert-storm suppression and deduplication."""

    def admit(self, detection: Detection) -> tuple[Detection, ...]:
        """Admit a detection, returning immediate output if not suppressed."""
        ...


class DetectionEngine:
    """Coordinates deterministic evaluation of registered detection rules."""

    def __init__(
        self,
        detectors: Sequence[Detector],
        window: EventWindow,
        series: MetricSeriesBuffer,
        clock: Clock | None = None,
        id_generator: IdGenerator | None = None,
        suppressor: DetectionSuppressor | None = None,
    ) -> None:
        self._detectors: tuple[Detector, ...] = tuple(detectors)
        self._window: EventWindow = window
        self._series: MetricSeriesBuffer = series
        self._clock: Clock = clock or SystemClock()
        self._id_gen: IdGenerator | None = id_generator
        self._suppressor: DetectionSuppressor | None = suppressor
        self._detector_failures: dict[str, int] = {}
        self._total_detections_emitted: int = 0

    @property
    def window(self) -> EventWindow:
        return self._window

    @property
    def series(self) -> MetricSeriesBuffer:
        return self._series

    def handle_event(self, event: Event[Any]) -> tuple[Detection, ...]:
        """Add event to window and evaluate all detectors in registered order."""
        self._window.add(event)
        now_utc = event.observed_at_utc

        emitted: list[Detection] = []
        for detector in self._detectors:
            try:
                dets = detector.evaluate(self._window, self._series, now_utc)
                for d in dets:
                    if self._suppressor is not None:
                        admitted = self._suppressor.admit(d)
                        emitted.extend(admitted)
                    else:
                        emitted.append(d)
            except Exception as err:
                self._detector_failures[detector.rule_id] = (
                    self._detector_failures.get(detector.rule_id, 0) + 1
                )
                logger.error(
                    f"Detector '{detector.rule_id}' raised unhandled exception: {err}",
                    exc_info=True,
                )

        self._total_detections_emitted += len(emitted)
        return tuple(emitted)

    def stats(self) -> Mapping[str, Any]:
        """Return engine execution statistics."""
        return {
            "total_detectors": len(self._detectors),
            "total_detections_emitted": self._total_detections_emitted,
            "detector_failures": dict(self._detector_failures),
            "window_stats": self._window.stats(),
            "series_stats": self._series.stats(),
        }
