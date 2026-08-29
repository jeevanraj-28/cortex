"""Injected Clock and Randomness primitives for deterministic testing.

Isolates all time, sleep, and random generation behind injectable protocols,
allowing unit tests to run in pure virtual time with zero wall-clock delay.
"""

from __future__ import annotations

import asyncio
import datetime
import random
import time
from collections.abc import Awaitable
from typing import (
    Any,
    Protocol,
    TypeVar,
)

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Clock Protocols & Implementations
# ---------------------------------------------------------------------------

class Clock(Protocol):
    """Abstract clock protocol owning time queries, sleeps, and timeouts."""

    def now_utc(self) -> datetime.datetime:
        """Return current time as timezone-aware UTC datetime."""
        ...

    def now_utc_iso(self) -> str:
        """Return current time in ISO-8601 UTC format."""
        ...

    def monotonic(self) -> float:
        """Return monotonic clock value in seconds."""
        ...

    async def sleep(self, seconds: float) -> None:
        """Asynchronously sleep for the specified duration."""
        ...

    async def timeout(self, coro: Awaitable[T], seconds: float) -> T:
        """Execute a coroutine with a timeout in seconds."""
        ...


class SystemClock(Clock):
    """Production clock using real system time, monotonic perf_counter, and asyncio."""

    def now_utc(self) -> datetime.datetime:
        return datetime.datetime.now(datetime.UTC)

    def now_utc_iso(self) -> str:
        return datetime.datetime.now(datetime.UTC).isoformat()

    def monotonic(self) -> float:
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        if seconds > 0:
            await asyncio.sleep(seconds)

    async def timeout(self, coro: Awaitable[T], seconds: float) -> T:
        return await asyncio.wait_for(coro, timeout=seconds)


class FrozenClock(Clock):
    """Frozen clock returning a fixed datetime and monotonic value."""

    def __init__(
        self,
        frozen_time: datetime.datetime | None = None,
        monotonic_value: float = 1000.0,
    ) -> None:
        if frozen_time is None:
            self._frozen_time = datetime.datetime(2026, 8, 28, 12, 0, 0, tzinfo=datetime.UTC)
        elif frozen_time.tzinfo is None:
            self._frozen_time = frozen_time.replace(tzinfo=datetime.UTC)
        else:
            self._frozen_time = frozen_time
        self._monotonic = monotonic_value

    def now_utc(self) -> datetime.datetime:
        return self._frozen_time

    def now_utc_iso(self) -> str:
        return self._frozen_time.isoformat()

    def monotonic(self) -> float:
        return self._monotonic

    async def sleep(self, seconds: float) -> None:
        pass

    async def timeout(self, coro: Awaitable[T], seconds: float) -> T:
        task: asyncio.Task[T] = asyncio.ensure_future(coro)
        return await task


class ManualClock(Clock):
    """Virtual-time deterministic clock for testing.

    Advances time explicitly via `advance(seconds)`. Sleeps and timeouts queue
    virtual deadlines which resolve synchronously when virtual time advances.
    """

    def __init__(self, start_monotonic: float = 1000.0) -> None:
        self._monotonic: float = start_monotonic
        self._utc_offset: float = 1774000000.0  # arbitrary stable epoch base
        self._sleepers: list[tuple[float, asyncio.Future[None]]] = []
        self._timeouts: list[tuple[float, asyncio.Task[Any]]] = []

    def now_utc(self) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(
            self._utc_offset + self._monotonic, tz=datetime.UTC
        )

    def now_utc_iso(self) -> str:
        dt = datetime.datetime.fromtimestamp(
            self._utc_offset + self._monotonic, tz=datetime.UTC
        )
        return dt.isoformat()

    def monotonic(self) -> float:
        return self._monotonic

    async def sleep(self, seconds: float) -> None:
        if seconds <= 0:
            await asyncio.sleep(0)
            return
        deadline = self._monotonic + seconds
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[None] = loop.create_future()
        self._sleepers.append((deadline, fut))
        self._sleepers.sort(key=lambda x: x[0])
        await fut

    async def timeout(self, coro: Awaitable[T], seconds: float) -> T:
        """Run coroutine with a virtual timeout."""
        task: asyncio.Task[T] = asyncio.ensure_future(coro)
        if task.done():
            return task.result()

        deadline = self._monotonic + seconds
        self._timeouts.append((deadline, task))
        try:
            return await task
        except asyncio.CancelledError:
            if self._monotonic >= deadline:
                raise TimeoutError(f"Task timed out after {seconds} virtual seconds")
            raise
        finally:
            self._timeouts = [(d, t) for d, t in self._timeouts if t is not task]

    def advance(self, seconds: float) -> None:
        """Advance virtual time and resolve all triggered sleepers and timeouts."""
        if seconds < 0:
            raise ValueError("Cannot advance virtual time backwards")
        self._monotonic += seconds

        # 1. Cancel tasks that exceeded virtual timeout deadline
        for deadline, task in list(self._timeouts):
            if self._monotonic >= deadline and not task.done():
                task.cancel()

        # 2. Wake up sleepers whose deadline has arrived
        ready: list[asyncio.Future[None]] = []
        remaining: list[tuple[float, asyncio.Future[None]]] = []
        for deadline, fut in self._sleepers:
            if self._monotonic >= deadline:
                ready.append(fut)
            else:
                remaining.append((deadline, fut))
        self._sleepers = remaining

        for fut in ready:
            if not fut.done():
                fut.set_result(None)


# ---------------------------------------------------------------------------
# Random Protocols & Implementations
# ---------------------------------------------------------------------------

class RandomGenerator(Protocol):
    """Abstract randomness provider."""

    def uniform(self, a: float, b: float) -> float:
        """Return a random float N such that a <= N <= b."""
        ...


class SystemRandom(RandomGenerator):
    """Production random generator using Python standard random."""

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)

    def uniform(self, a: float, b: float) -> float:
        return self._rng.uniform(a, b)


class DeterministicRandom(RandomGenerator):
    """Predictable random generator for deterministic testing."""

    def __init__(self, fixed_ratio: float = 0.5) -> None:
        """fixed_ratio: ratio between 0.0 and 1.0 to pick between a and b."""
        self._fixed_ratio = fixed_ratio

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self._fixed_ratio
