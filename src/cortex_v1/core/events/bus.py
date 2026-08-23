"""Bounded two-lane EventBus with subscriber isolation and explicit overflow policies.

Two lanes:
- CRITICAL: lifecycle facts; applies bounded backpressure then quarantines.
- METRIC: state changes; coalesces by key then drops oldest.

Provides full observable stats with the reconciliation invariant:
published = delivered + coalesced + dropped + in_queue
"""
from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.events.envelope import (
    Event,
    EventLane,
    EventType,
)
from cortex_v1.core.events.subscriber_queue import (
    PutOutcome,
    SubscriberQueue,
)

logger = logging.getLogger("cortex.events.bus")

__all__ = [
    "OverflowPolicy",
    "SubscriptionOptions",
    "BusStatsSnapshot",
    "BusStoppedError",
    "EventBus",
]


class OverflowPolicy(str, Enum):
    """Overflow policy applied when subscriber queue capacity is exceeded."""

    BACKPRESSURE_THEN_QUARANTINE = "backpressure_then_quarantine"
    COALESCE_THEN_DROP_OLDEST = "coalesce_then_drop_oldest"


@dataclass(frozen=True, slots=True)
class SubscriptionOptions:
    """Configuration for an event bus subscriber."""

    subscriber_id: str
    lanes: frozenset[EventLane]
    event_types: frozenset[EventType] | None
    queue_maxsize: int
    overflow_policy: OverflowPolicy
    max_consecutive_failures: int

    def __post_init__(self) -> None:
        if not self.subscriber_id:
            raise ValueError("subscriber_id must be non-empty")
        if self.queue_maxsize <= 0:
            raise ValueError(f"queue_maxsize must be > 0, got {self.queue_maxsize}")
        if self.max_consecutive_failures <= 0:
            raise ValueError(
                f"max_consecutive_failures must be > 0, got {self.max_consecutive_failures}"
            )


@dataclass(frozen=True, slots=True)
class BusStatsSnapshot:
    """Immutable snapshot of event bus telemetry."""

    events_published: Mapping[EventLane, int]
    events_delivered: Mapping[str, int]
    events_dropped: Mapping[str, int]
    events_coalesced: Mapping[str, int]
    events_in_queue: Mapping[str, int]
    queue_high_water: Mapping[str, int]
    handler_failures: Mapping[str, int]
    quarantined_subscribers: tuple[str, ...]
    backpressure_waits: int
    backpressure_timeouts: int


class BusStoppedError(Exception):
    """Raised when publishing to an event bus that has been stopped."""


class _SubscriberRegistration:
    """Internal registration state for a single subscriber."""

    def __init__(
        self,
        options: SubscriptionOptions,
        handler: Callable[[Event[Any]], Awaitable[None] | None],
    ) -> None:
        self.options: SubscriptionOptions = options
        self.handler: Callable[[Event[Any]], Awaitable[None] | None] = handler
        self.queue: SubscriberQueue = SubscriberQueue(options.queue_maxsize)
        self.task: asyncio.Task[None] | None = None
        self.consecutive_failures: int = 0
        self.handler_failures: int = 0
        self.events_delivered: int = 0
        self.events_dropped: int = 0
        self.events_coalesced: int = 0
        self.is_quarantined: bool = False


class EventBus:
    """Two-lane event bus with per-subscriber isolation and observable overflow."""

    def __init__(
        self,
        clock: Clock | None = None,
        critical_publish_timeout_seconds: float = 2.0,
    ) -> None:
        self._clock: Clock = clock or SystemClock()
        self._critical_timeout: float = critical_publish_timeout_seconds
        self._subscribers: dict[str, _SubscriberRegistration] = {}
        self._published_counts: dict[EventLane, int] = {
            EventLane.CRITICAL: 0,
            EventLane.METRIC: 0,
        }
        self._backpressure_waits: int = 0
        self._backpressure_timeouts: int = 0
        self._is_running: bool = False
        self._is_stopped: bool = False

    @property
    def clock(self) -> Clock:
        return self._clock

    @property
    def is_running(self) -> bool:
        return self._is_running

    def subscribe(
        self,
        options: SubscriptionOptions,
        handler: Callable[[Event[Any]], Awaitable[None] | None],
    ) -> None:
        """Register a subscriber with the event bus."""
        reg = _SubscriberRegistration(options=options, handler=handler)
        self._subscribers[options.subscriber_id] = reg
        if self._is_running and not self._is_stopped:
            reg.task = asyncio.create_task(self._consumer_loop(reg))

    async def start(self) -> None:
        """Start consumer loops for all registered subscribers."""
        if self._is_running or self._is_stopped:
            return
        self._is_running = True
        for reg in self._subscribers.values():
            if reg.task is None or reg.task.done():
                reg.task = asyncio.create_task(self._consumer_loop(reg))

    async def stop(self) -> None:
        """Cancel all consumer tasks and stop the bus idempotently."""
        if self._is_stopped:
            return
        self._is_running = False
        self._is_stopped = True

        tasks: list[asyncio.Task[None]] = []
        for reg in self._subscribers.values():
            if reg.task and not reg.task.done():
                reg.task.cancel()
                tasks.append(reg.task)

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        for reg in self._subscribers.values():
            reg.task = None

    async def drain(self, timeout: float = 5.0) -> None:
        """Await delivery of all currently queued events across subscribers."""
        start_mono = self._clock.monotonic()
        while any(reg.queue.size > 0 for reg in self._subscribers.values() if not reg.is_quarantined):
            if (self._clock.monotonic() - start_mono) > timeout:
                logger.warning("EventBus drain timed out before all queues cleared")
                break
            await asyncio.sleep(0.01)

    async def publish(self, event: Event[Any]) -> None:
        """Publish an event to all matching subscribers according to their lane policy."""
        if self._is_stopped:
            raise BusStoppedError("Cannot publish to stopped EventBus")

        self._published_counts[event.lane] = self._published_counts.get(event.lane, 0) + 1

        for reg in list(self._subscribers.values()):
            if not self._matches_filter(reg.options, event):
                continue

            if reg.is_quarantined:
                reg.events_dropped += 1
                logger.warning(
                    f"Dropped event {event.event_id} for quarantined subscriber {reg.options.subscriber_id}"
                )
                continue

            if event.lane == EventLane.METRIC:
                outcome, dropped_evt = reg.queue.try_put_metric(event)
                if outcome == PutOutcome.COALESCED:
                    reg.events_coalesced += 1
                elif outcome == PutOutcome.DROPPED_OLDEST:
                    reg.events_dropped += 1
                    logger.debug(
                        f"Metric overflow dropped oldest event {dropped_evt.event_id if dropped_evt else 'unknown'} "
                        f"for subscriber {reg.options.subscriber_id}"
                    )
            else:  # CRITICAL lane
                outcome = reg.queue.try_put_critical(event)
                if outcome == PutOutcome.FULL:
                    self._backpressure_waits += 1
                    delivered = await self._await_critical_backpressure(reg, event)
                    if not delivered:
                        # Backpressure timed out -> quarantine subscriber
                        self._backpressure_timeouts += 1
                        reg.is_quarantined = True
                        reg.events_dropped += 1
                        logger.error(
                            f"Critical backpressure timed out for subscriber {reg.options.subscriber_id} "
                            f"on event {event.event_id}; quarantined subscriber"
                        )

    async def _await_critical_backpressure(
        self,
        reg: _SubscriberRegistration,
        event: Event[Any],
    ) -> bool:
        """Wait with timeout for queue space to become available for a critical event."""
        start_mono = self._clock.monotonic()
        while (self._clock.monotonic() - start_mono) < self._critical_timeout:
            outcome = reg.queue.try_put_critical(event)
            if outcome == PutOutcome.ACCEPTED:
                return True
            try:
                await self._clock.sleep(0.05)
            except asyncio.CancelledError:
                return False
        return False

    def _matches_filter(self, opts: SubscriptionOptions, event: Event[Any]) -> bool:
        if event.lane not in opts.lanes:
            return False
        if opts.event_types is not None and event.event_type not in opts.event_types:
            return False
        return True

    async def _consumer_loop(self, reg: _SubscriberRegistration) -> None:
        """Independent worker loop consuming events for a single subscriber."""
        while self._is_running and not reg.is_quarantined:
            event = reg.queue.pop_nowait()
            if event is None:
                try:
                    await reg.queue.has_items_event.wait()
                except asyncio.CancelledError:
                    break
                continue

            try:
                if inspect.iscoroutinefunction(reg.handler):
                    await reg.handler(event)
                else:
                    res = reg.handler(event)
                    if inspect.isawaitable(res):
                        await res
                reg.consecutive_failures = 0
                reg.events_delivered += 1
            except asyncio.CancelledError:
                break
            except Exception as err:
                reg.consecutive_failures += 1
                reg.handler_failures += 1
                logger.error(
                    f"Subscriber {reg.options.subscriber_id} raised exception on event {event.event_id}: {err}",
                    exc_info=True,
                )
                if reg.consecutive_failures >= reg.options.max_consecutive_failures:
                    reg.is_quarantined = True
                    logger.error(
                        f"Subscriber {reg.options.subscriber_id} reached {reg.consecutive_failures} "
                        "consecutive failures; quarantined"
                    )

    def stats(self) -> BusStatsSnapshot:
        """Capture an immutable snapshot of event bus telemetry."""
        return BusStatsSnapshot(
            events_published=dict(self._published_counts),
            events_delivered={sub_id: reg.events_delivered for sub_id, reg in self._subscribers.items()},
            events_dropped={sub_id: reg.events_dropped for sub_id, reg in self._subscribers.items()},
            events_coalesced={sub_id: reg.events_coalesced for sub_id, reg in self._subscribers.items()},
            events_in_queue={sub_id: reg.queue.size for sub_id, reg in self._subscribers.items()},
            queue_high_water={sub_id: reg.queue.high_water for sub_id, reg in self._subscribers.items()},
            handler_failures={sub_id: reg.handler_failures for sub_id, reg in self._subscribers.items()},
            quarantined_subscribers=tuple(
                sub_id for sub_id, reg in self._subscribers.items() if reg.is_quarantined
            ),
            backpressure_waits=self._backpressure_waits,
            backpressure_timeouts=self._backpressure_timeouts,
        )
