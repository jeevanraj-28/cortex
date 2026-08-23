"""ObservationScheduler and ObserverHealth tracking.

Coordinates independent observation loops for all registered observers.
Guarantees:
- One asyncio task per observer, independent intervals.
- In-flight overrun guard (no overlapping cycles per observer).
- Startup jitter in [0, interval) and per-cycle jitter.
- Clock-aware attempt timeout handling (emits TIMED_OUT result with data=None).
- Exponential backoff on failure (1 -> 2 -> 4 -> 8 -> 16 -> 30s) capped at 30s.
- Backoff reset on first success.
- Clean cooperative cancellation without partial fabrication.
- Total failure isolation: one observer raising never affects others.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import (
    Any,
    Protocol,
)

from cortex_v1.core.clock import Clock, RandomGenerator, SystemClock, SystemRandom
from cortex_v1.core.contracts import (
    ObservationResult,
    ObservationStatus,
)

logger = logging.getLogger("cortex.scheduler")


# ---------------------------------------------------------------------------
# Observer Health Record
# ---------------------------------------------------------------------------

@dataclass
class ObserverHealth:
    """Live health and diagnostic state of a single scheduled observer."""

    observer_id: str
    consecutive_failures: int = 0
    last_status: ObservationStatus | None = None
    last_error_code: str | None = None
    last_observed_utc: str | None = None
    current_interval_seconds: float = 1.0
    next_retry_seconds: float | None = None
    sequence_count: int = 0
    timeout_count: int = 0
    skipped_overrun_count: int = 0
    total_attempts: int = 0

    @property
    def is_backing_off(self) -> bool:
        """Return True if the observer is currently experiencing failures and backing off."""
        return self.consecutive_failures > 0

    def record_result(self, result: ObservationResult[Any]) -> None:
        """Update health record with a completed observation result."""
        self.total_attempts += 1
        self.sequence_count = result.sequence
        self.last_status = result.status
        self.last_observed_utc = result.observed_at_utc

        if result.status == ObservationStatus.SUCCESS or result.status == ObservationStatus.PARTIAL:
            self.consecutive_failures = 0
            self.last_error_code = None
            self.next_retry_seconds = None
        elif result.status == ObservationStatus.TIMED_OUT:
            self.consecutive_failures += 1
            self.timeout_count += 1
            self.last_error_code = result.error_code
        else:  # FAILED or UNAVAILABLE
            self.consecutive_failures += 1
            self.last_error_code = result.error_code

    def record_skipped_overrun(self) -> None:
        """Record an in-flight overrun skip."""
        self.skipped_overrun_count += 1

    def to_dict(self) -> dict[str, Any]:
        """Return serializable dictionary representation for CLI/status."""
        return {
            "observer_id": self.observer_id,
            "consecutive_failures": self.consecutive_failures,
            "last_status": self.last_status.value if self.last_status else None,
            "last_error_code": self.last_error_code,
            "last_observed_utc": self.last_observed_utc,
            "current_interval_seconds": self.current_interval_seconds,
            "next_retry_seconds": self.next_retry_seconds,
            "sequence_count": self.sequence_count,
            "timeout_count": self.timeout_count,
            "skipped_overrun_count": self.skipped_overrun_count,
            "total_attempts": self.total_attempts,
        }


# ---------------------------------------------------------------------------
# Schedulable Observer Protocol
# ---------------------------------------------------------------------------

class SchedulableObserver(Protocol):
    """Interface required by the scheduler for observation targets."""

    @property
    def name(self) -> str:
        ...

    @property
    def version(self) -> str:
        ...

    async def observe_async(self) -> ObservationResult[Any]:
        ...

    def make_fallback_result(
        self,
        status: ObservationStatus,
        error_code: str,
        error_detail: str | None = None,
        duration_ms: float = 0.0,
    ) -> ObservationResult[Any]:
        ...


# ---------------------------------------------------------------------------
# Observation Sink Protocol
# ---------------------------------------------------------------------------

class ObservationSink(Protocol):
    """Interface for receiving observation results from the scheduler."""

    def handle_result(self, result: ObservationResult[Any]) -> None:
        ...


# ---------------------------------------------------------------------------
# Backoff Helper
# ---------------------------------------------------------------------------

def compute_exponential_backoff(
    consecutive_failures: int,
    base_sequence: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0, 16.0, 30.0),
    max_backoff: float = 30.0,
) -> float:
    """Compute exponential backoff value capped at max_backoff."""
    if consecutive_failures <= 0:
        return 0.0
    idx = min(consecutive_failures - 1, len(base_sequence) - 1)
    return min(base_sequence[idx], max_backoff)


# ---------------------------------------------------------------------------
# Observation Registration
# ---------------------------------------------------------------------------

@dataclass
class ObserverRegistration:
    """Configuration and state for a single scheduled observer."""

    observer: SchedulableObserver
    interval_seconds: float = 5.0
    attempt_timeout_seconds: float = 5.0
    jitter_ratio: float = 0.10
    max_backoff_seconds: float = 30.0
    health: ObserverHealth = field(init=False)
    in_flight: bool = field(default=False, init=False)
    task: asyncio.Task[None] | None = field(default=None, init=False)
    results_sink: Callable[[ObservationResult[Any]], None] | None = None

    def __post_init__(self) -> None:
        self.health = ObserverHealth(
            observer_id=self.observer.name,
            current_interval_seconds=self.interval_seconds,
        )


# ---------------------------------------------------------------------------
# Observation Scheduler
# ---------------------------------------------------------------------------

class ObservationScheduler:
    """Coordinates concurrent, isolated observation loops for all observers."""

    def __init__(
        self,
        clock: Clock | None = None,
        random_gen: RandomGenerator | None = None,
        result_sink: ObservationSink | None = None,
    ) -> None:
        self._clock: Clock = clock or SystemClock()
        self._random: RandomGenerator = random_gen or SystemRandom()
        self._result_sink: ObservationSink | None = result_sink
        self._registrations: dict[str, ObserverRegistration] = {}
        self._is_running: bool = False

    @property
    def clock(self) -> Clock:
        return self._clock

    @property
    def result_sink(self) -> ObservationSink | None:
        return self._result_sink

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def observers(self) -> dict[str, SchedulableObserver]:
        return {name: reg.observer for name, reg in self._registrations.items()}

    @property
    def registrations(self) -> dict[str, ObserverRegistration]:
        return dict(self._registrations)

    def health(self, observer_id: str) -> ObserverHealth | None:
        return self.get_health(observer_id)

    def register(
        self,
        observer: SchedulableObserver,
        interval_seconds: float = 5.0,
        attempt_timeout_seconds: float = 5.0,
        jitter_ratio: float = 0.10,
        results_sink: Callable[[ObservationResult[Any]], None] | None = None,
    ) -> None:
        """Register an observer with the scheduler."""
        reg = ObserverRegistration(
            observer=observer,
            interval_seconds=interval_seconds,
            attempt_timeout_seconds=attempt_timeout_seconds,
            jitter_ratio=jitter_ratio,
            results_sink=results_sink,
        )
        self._registrations[observer.name] = reg

    def get_health(self, observer_id: str) -> ObserverHealth | None:
        """Retrieve health record for a registered observer."""
        reg = self._registrations.get(observer_id)
        return reg.health if reg else None

    def get_all_health(self) -> dict[str, ObserverHealth]:
        """Retrieve health records for all registered observers."""
        return {name: reg.health for name, reg in self._registrations.items()}

    async def start(self) -> None:
        """Start all scheduled observation tasks."""
        if self._is_running:
            return

        self._is_running = True
        logger.info(f"Starting ObservationScheduler with {len(self._registrations)} observers")

        for reg in self._registrations.values():
            reg.task = asyncio.create_task(self._run_observer_loop(reg))

    async def stop(self) -> None:
        """Gracefully cancel and await all observation tasks."""
        if not self._is_running:
            return

        logger.info("Stopping ObservationScheduler...")
        self._is_running = False

        tasks: list[asyncio.Task[None]] = []
        for reg in self._registrations.values():
            if reg.task and not reg.task.done():
                reg.task.cancel()
                tasks.append(reg.task)

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        for reg in self._registrations.values():
            reg.task = None

        logger.info("ObservationScheduler stopped")

    async def _run_observer_loop(self, reg: ObserverRegistration) -> None:
        """Execution loop for a single observer."""
        obs = reg.observer

        # 1. Startup jitter: uniform in [0, interval_seconds) to de-synchronize observers
        startup_delay = self._random.uniform(0.0, max(0.01, reg.interval_seconds))
        try:
            await self._clock.sleep(startup_delay)
        except asyncio.CancelledError:
            return

        # 2. Main observation loop
        while self._is_running:
            # Check in-flight guard: skip cycle if previous attempt is still running
            if reg.in_flight:
                reg.health.record_skipped_overrun()
                logger.warning(
                    f"Observer '{obs.name}' skipped overrun (attempt still in-flight)"
                )
                try:
                    await self._clock.sleep(reg.interval_seconds)
                except asyncio.CancelledError:
                    break
                continue

            reg.in_flight = True
            start_mono = self._clock.monotonic()
            result: ObservationResult[Any] | None = None

            try:
                # Execute with clock-aware timeout
                result = await self._clock.timeout(
                    obs.observe_async(), reg.attempt_timeout_seconds
                )
            except TimeoutError:
                dur = (self._clock.monotonic() - start_mono) * 1000.0
                result = obs.make_fallback_result(
                    status=ObservationStatus.TIMED_OUT,
                    error_code="OBSERVER_TIMEOUT",
                    error_detail=f"Attempt timed out after {reg.attempt_timeout_seconds}s",
                    duration_ms=dur,
                )
                logger.warning(
                    f"Observer '{obs.name}' timed out after {reg.attempt_timeout_seconds}s"
                )
            except asyncio.CancelledError:
                reg.in_flight = False
                break
            except Exception as err:
                dur = (self._clock.monotonic() - start_mono) * 1000.0
                result = obs.make_fallback_result(
                    status=ObservationStatus.FAILED,
                    error_code="UNHANDLED_OBSERVER_EXCEPTION",
                    error_detail=f"{type(err).__name__}: {err}",
                    duration_ms=dur,
                )
                logger.error(
                    f"Observer '{obs.name}' raised unhandled exception: {err}",
                    exc_info=True,
                )
            finally:
                reg.in_flight = False

            if result is not None:
                reg.health.record_result(result)
                if reg.results_sink:
                    try:
                        reg.results_sink(result)
                    except Exception as sink_err:
                        logger.error(f"Results sink error for '{obs.name}': {sink_err}")
                if self._result_sink is not None:
                    try:
                        self._result_sink.handle_result(result)
                    except Exception as sink_err:
                        logger.error(
                            f"Global result sink error for '{obs.name}': {sink_err}"
                        )

            # 3. Calculate delay before next attempt
            if reg.health.consecutive_failures > 0:
                base_delay = compute_exponential_backoff(
                    reg.health.consecutive_failures,
                    max_backoff=reg.max_backoff_seconds,
                )
            else:
                base_delay = reg.interval_seconds

            # Apply per-cycle jitter (± jitter_ratio)
            jitter = self._random.uniform(-reg.jitter_ratio, reg.jitter_ratio)
            delay = max(0.05, base_delay * (1.0 + jitter))
            reg.health.next_retry_seconds = delay

            try:
                await self._clock.sleep(delay)
            except asyncio.CancelledError:
                break
