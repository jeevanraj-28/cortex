"""Bounded in-memory event window for detection rule evaluation.

Enforces bounds by both maximum count and maximum retention age, tracking eviction counters.
Guarantees insertion order preservation (never set/dict-ordered).
"""
from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from typing import Any

from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.events.envelope import Event, EventType

__all__ = ["EventWindow"]


class EventWindow:
    """Bounded, time-ordered sliding event window."""

    def __init__(
        self,
        clock: Clock | None = None,
        max_events: int = 1000,
        max_age_seconds: float = 3600.0,
    ) -> None:
        if max_events <= 0:
            raise ValueError(f"max_events must be > 0, got {max_events}")
        if max_age_seconds <= 0.0:
            raise ValueError(f"max_age_seconds must be > 0.0, got {max_age_seconds}")

        self._clock: Clock = clock or SystemClock()
        self._max_events: int = max_events
        self._max_age: float = max_age_seconds
        self._events: deque[Event[Any]] = deque()
        self._age_evictions: int = 0
        self._count_evictions: int = 0

    @property
    def clock(self) -> Clock:
        return self._clock

    def add(self, event: Event[Any]) -> None:
        """Add an event and enforce both age and count bounds."""
        self._events.append(event)
        self._evict_old()

    def _evict_old(self) -> None:
        current_mono = self._clock.monotonic()
        # 1. Evict by age
        while self._events and (current_mono - self._events[0].monotonic_ts > self._max_age):
            self._events.popleft()
            self._age_evictions += 1

        # 2. Evict by count
        while len(self._events) > self._max_events:
            self._events.popleft()
            self._count_evictions += 1

    def events(self) -> tuple[Event[Any], ...]:
        """Return all active events in insertion order (oldest first)."""
        self._evict_old()
        return tuple(self._events)

    def of_type(self, event_type: EventType) -> tuple[Event[Any], ...]:
        """Return active events of the specified EventType in insertion order."""
        self._evict_old()
        return tuple(e for e in self._events if e.event_type == event_type)

    def stats(self) -> Mapping[str, int]:
        """Return window capacity and eviction telemetry."""
        return {
            "total_events": len(self._events),
            "age_evictions": self._age_evictions,
            "count_evictions": self._count_evictions,
        }

    def clear(self) -> None:
        """Clear all events in the window."""
        self._events.clear()
