"""PersistenceSubscriber receiving events and detections for asynchronous storage."""
from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Any, Protocol

from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.detection.contracts import Detection
from cortex_v1.core.events.envelope import Event
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.detections import DetectionRepository
from cortex_v1.core.storage.repositories.events import EventRepository
from cortex_v1.core.storage.writer import SubmitOutcome

logger = logging.getLogger(__name__)

__all__ = [
    "DetectionSink",
    "PersistenceSubscriber",
]


class DetectionSink(Protocol):
    """Protocol for downstream consumers of evaluated detections."""

    def handle_detection(self, detection: Detection) -> None:
        """Process a single evaluated detection."""
        ...


class PersistenceSubscriber:
    """Subscribes to events on the bus and detections from the runner/engine to persist them."""

    def __init__(
        self,
        engine: StorageEngine,
        clock: Clock | None = None,
    ) -> None:
        self._engine = engine
        self._clock = clock or SystemClock()
        self._event_repo = EventRepository()
        self._detection_repo = DetectionRepository()

        self._lock = threading.Lock()
        self._events_submitted = 0
        self._events_persisted = 0
        self._events_spilled = 0
        self._events_not_persisted = 0

        self._detections_submitted = 0
        self._detections_persisted = 0
        self._detections_spilled = 0
        self._detections_not_persisted = 0

    def handle_event(self, event: Event[Any]) -> None:
        """Handle incoming bus event without blocking the bus thread."""
        now_utc = datetime.now(UTC)
        unit = self._event_repo.append(event, now_utc)
        outcome = self._engine.submit(unit)

        with self._lock:
            self._events_submitted += 1
            if outcome == SubmitOutcome.ACCEPTED:
                self._events_persisted += 1
            elif outcome == SubmitOutcome.SPILLED:
                self._events_spilled += 1
            else:
                self._events_not_persisted += 1

    def handle_detection(self, detection: Detection) -> None:
        """Handle incoming evaluated detection."""
        now_utc = datetime.now(UTC)
        unit = self._detection_repo.append(detection, now_utc)
        outcome = self._engine.submit(unit)

        with self._lock:
            self._detections_submitted += 1
            if outcome == SubmitOutcome.ACCEPTED:
                self._detections_persisted += 1
            elif outcome == SubmitOutcome.SPILLED:
                self._detections_spilled += 1
            else:
                self._detections_not_persisted += 1

    def stats(self) -> dict[str, int]:
        """Return snapshot of persistence counters."""
        with self._lock:
            return {
                "events_submitted": self._events_submitted,
                "events_persisted": self._events_persisted,
                "events_spilled": self._events_spilled,
                "events_not_persisted": self._events_not_persisted,
                "detections_submitted": self._detections_submitted,
                "detections_persisted": self._detections_persisted,
                "detections_spilled": self._detections_spilled,
                "detections_not_persisted": self._detections_not_persisted,
            }
