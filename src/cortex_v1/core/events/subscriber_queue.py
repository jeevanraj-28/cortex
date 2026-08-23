"""Per-subscriber queue supporting coalescing, bounded capacity, and high-water tracking.

Used by EventBus to provide isolated, non-blocking queues for each subscriber.
"""
from __future__ import annotations

import asyncio
import dataclasses
from collections import deque
from enum import Enum
from typing import Any

from cortex_v1.core.events.envelope import Event

__all__ = [
    "PutOutcome",
    "SubscriberQueue",
]


class PutOutcome(str, Enum):
    """Result of attempting to put an event into a SubscriberQueue."""

    ACCEPTED = "accepted"
    COALESCED = "coalesced"
    DROPPED_OLDEST = "dropped_oldest"
    FULL = "full"


class SubscriberQueue:
    """Bounded per-subscriber event queue with in-place metric coalescing.

    Enforces maxsize and tracks high-water mark.
    """

    def __init__(self, maxsize: int) -> None:
        if maxsize <= 0:
            raise ValueError(f"queue_maxsize must be > 0, got {maxsize}")
        self._maxsize: int = maxsize
        self._queue: deque[Event[Any]] = deque()
        self._high_water: int = 0
        self._has_items: asyncio.Event = asyncio.Event()
        self._has_space: asyncio.Event = asyncio.Event()
        self._has_space.set()

    @property
    def maxsize(self) -> int:
        return self._maxsize

    @property
    def size(self) -> int:
        return len(self._queue)

    @property
    def high_water(self) -> int:
        return self._high_water

    @property
    def has_items_event(self) -> asyncio.Event:
        return self._has_items

    @property
    def has_space_event(self) -> asyncio.Event:
        return self._has_space

    def _coalescing_key(self, event: Event[Any]) -> tuple[str, str, str]:
        actor_id = event.actor.identity if event.actor else ""
        resource_id = event.resource.identity if event.resource else ""
        return (event.event_type.value, actor_id, resource_id)

    def try_put_metric(self, event: Event[Any]) -> tuple[PutOutcome, Event[Any] | None]:
        """Attempt to put a metric event with coalescing and drop-oldest fallback."""
        key = self._coalescing_key(event)

        # 1. Attempt coalescing into existing queued event
        for idx, existing in enumerate(self._queue):
            if self._coalescing_key(existing) == key:
                coalesced_event = dataclasses.replace(
                    event,
                    coalesced_count=existing.coalesced_count + 1,
                )
                self._queue[idx] = coalesced_event
                return PutOutcome.COALESCED, None

        # 2. Check capacity
        if len(self._queue) < self._maxsize:
            self._queue.append(event)
            self._update_high_water()
            self._has_items.set()
            if len(self._queue) >= self._maxsize:
                self._has_space.clear()
            return PutOutcome.ACCEPTED, None

        # 3. Evict oldest and append
        dropped = self._queue.popleft()
        self._queue.append(event)
        self._update_high_water()
        self._has_items.set()
        return PutOutcome.DROPPED_OLDEST, dropped

    def try_put_critical(self, event: Event[Any]) -> PutOutcome:
        """Attempt to put a critical event without dropping."""
        if len(self._queue) < self._maxsize:
            self._queue.append(event)
            self._update_high_water()
            self._has_items.set()
            if len(self._queue) >= self._maxsize:
                self._has_space.clear()
            return PutOutcome.ACCEPTED
        return PutOutcome.FULL

    def pop_nowait(self) -> Event[Any] | None:
        """Pop an event immediately if available, otherwise return None."""
        if not self._queue:
            return None
        event = self._queue.popleft()
        if not self._queue:
            self._has_items.clear()
        if len(self._queue) < self._maxsize:
            self._has_space.set()
        return event

    def _update_high_water(self) -> None:
        if len(self._queue) > self._high_water:
            self._high_water = len(self._queue)
