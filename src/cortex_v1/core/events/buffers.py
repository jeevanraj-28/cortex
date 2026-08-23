"""Bounded in-memory ring buffers for event and detection history.

Used by operator CLI commands and dashboard queries.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from typing import Any

from cortex_v1.core.detection.contracts import Detection, Severity
from cortex_v1.core.events.envelope import Event, EventLane, EventType

__all__ = [
    "EventRingBuffer",
    "DetectionRingBuffer",
]


class EventRingBuffer:
    """Bounded, FIFO ring buffer storing recent events with filterable queries."""

    def __init__(self, max_events: int = 1000) -> None:
        if max_events <= 0:
            raise ValueError(f"max_events must be > 0, got {max_events}")
        self._max_events: int = max_events
        self._buffer: deque[Event[Any]] = deque(maxlen=max_events)
        self._total_appended: int = 0

    def append(self, event: Event[Any]) -> None:
        """Append an event to the ring."""
        self._buffer.append(event)
        self._total_appended += 1

    def recent(
        self,
        *,
        limit: int | None = None,
        lane: EventLane | None = None,
        event_type: EventType | None = None,
    ) -> tuple[Event[Any], ...]:
        """Return recent events matching filters in insertion order (oldest first)."""
        filtered = [
            e
            for e in self._buffer
            if (lane is None or e.lane == lane)
            and (event_type is None or e.event_type == event_type)
        ]
        if limit is not None and limit > 0:
            filtered = filtered[-limit:]
        return tuple(filtered)

    def stats(self) -> Mapping[str, int]:
        """Return buffer telemetry."""
        return {
            "current_size": len(self._buffer),
            "max_capacity": self._max_events,
            "total_appended": self._total_appended,
        }

    def clear(self) -> None:
        """Clear the buffer."""
        self._buffer.clear()


class DetectionRingBuffer:
    """Bounded, FIFO ring buffer storing recent detections with filterable queries."""

    def __init__(self, max_detections: int = 500) -> None:
        if max_detections <= 0:
            raise ValueError(f"max_detections must be > 0, got {max_detections}")
        self._max_detections: int = max_detections
        self._buffer: deque[Detection] = deque(maxlen=max_detections)
        self._total_appended: int = 0

    def append(self, detection: Detection) -> None:
        """Append a detection to the ring."""
        self._buffer.append(detection)
        self._total_appended += 1

    def recent(
        self,
        *,
        limit: int | None = None,
        severity: Severity | None = None,
        rule_id: str | None = None,
    ) -> tuple[Detection, ...]:
        """Return recent detections matching filters in insertion order (oldest first)."""
        filtered = [
            d
            for d in self._buffer
            if (severity is None or d.severity == severity)
            and (rule_id is None or d.rule_id == rule_id)
        ]
        if limit is not None and limit > 0:
            filtered = filtered[-limit:]
        return tuple(filtered)

    def stats(self) -> Mapping[str, int]:
        """Return buffer telemetry."""
        return {
            "current_size": len(self._buffer),
            "max_capacity": self._max_detections,
            "total_appended": self._total_appended,
        }

    def clear(self) -> None:
        """Clear the buffer."""
        self._buffer.clear()
