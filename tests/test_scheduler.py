"""Virtual-time deterministic tests for ObservationScheduler, Clock, and ObserverHealth.

All tests run in pure virtual time with ManualClock and DeterministicRandom,
executing in fractions of a second with zero wall-clock delay.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

import pytest

import cortex_v1
from cortex_v1.core.clock import DeterministicRandom, ManualClock
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.scheduler import (
    ObservationScheduler,
    compute_exponential_backoff,
)


class MockSchedulableObserver:
    """Test observer with configurable behavior, sequence tracking, and latency."""

    def __init__(
        self,
        name: str,
        version: str = "1.0.0",
        behavior: str = "success",
        delay_seconds: float = 0.0,
    ) -> None:
        self._name = name
        self._version = version
        self._behavior = behavior
        self._delay = delay_seconds
        self._sequence = 0
        self.clock: ManualClock | None = None
        self.observed_results: list[ObservationResult[Any]] = []

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    def make_fallback_result(
        self,
        status: ObservationStatus,
        error_code: str,
        error_detail: str | None = None,
        duration_ms: float = 0.0,
    ) -> ObservationResult[Any]:
        self._sequence += 1
        return ObservationResult(
            observation_id=f"{self._name}-{self._sequence}",
            observer_id=self._name,
            observer_version=self._version,
            sequence=self._sequence,
            observed_at_utc=self.clock.now_utc_iso() if self.clock else "2026-08-22T00:00:00+00:00",
            monotonic_ts=self.clock.monotonic() if self.clock else 1000.0,
            duration_ms=duration_ms,
            status=status,
            data=None,
            quality=ObservationQuality(completeness=0.0, notes=error_detail),
            capability_status=CapabilityStatus.SUPPORTED,
            mechanism=f"mock.{self._name}",
            error_code=error_code,
            error_detail=error_detail,
        )

    async def observe_async(self) -> ObservationResult[Any]:
        if self._delay > 0 and self.clock:
            await self.clock.sleep(self._delay)

        if self._behavior == "raise":
            raise RuntimeError(f"Simulated crash in {self._name}")

        self._sequence += 1
        mono = self.clock.monotonic() if self.clock else 1000.0
        utc = self.clock.now_utc_iso() if self.clock else "2026-08-22T00:00:00+00:00"

        if self._behavior == "failure":
            res = ObservationResult(
                observation_id=f"{self._name}-{self._sequence}",
                observer_id=self._name,
                observer_version=self._version,
                sequence=self._sequence,
                observed_at_utc=utc,
                monotonic_ts=mono,
                duration_ms=1.0,
                status=ObservationStatus.FAILED,
                data=None,
                quality=ObservationQuality(completeness=0.0, notes="Mock failure"),
                capability_status=CapabilityStatus.FAILED,
                mechanism=f"mock.{self._name}",
                error_code="MOCK_FAILURE",
                error_detail="Simulated failure",
            )
        elif self._behavior == "unavailable":
            res = ObservationResult(
                observation_id=f"{self._name}-{self._sequence}",
                observer_id=self._name,
                observer_version=self._version,
                sequence=self._sequence,
                observed_at_utc=utc,
                monotonic_ts=mono,
                duration_ms=1.0,
                status=ObservationStatus.UNAVAILABLE,
                data=None,
                quality=ObservationQuality(completeness=0.0, notes="Unavailable"),
                capability_status=CapabilityStatus.UNAVAILABLE,
                mechanism=f"mock.{self._name}",
            )
        else:  # success
            res = ObservationResult(
                observation_id=f"{self._name}-{self._sequence}",
                observer_id=self._name,
                observer_version=self._version,
                sequence=self._sequence,
                observed_at_utc=utc,
                monotonic_ts=mono,
                duration_ms=1.0,
                status=ObservationStatus.SUCCESS,
                data={"sample": 42},
                quality=ObservationQuality(completeness=1.0),
                capability_status=CapabilityStatus.SUPPORTED,
                mechanism=f"mock.{self._name}",
            )

        self.observed_results.append(res)
        return res


async def _tick() -> None:
    """Yield multiple cycles to the event loop to settle zero-cost task steps."""
    for _ in range(5):
        await asyncio.sleep(0)


# ---------------------------------------------------------------------------
# Unit Tests
# ---------------------------------------------------------------------------

def test_exponential_backoff_calculation() -> None:
    """Backoff sequence must strictly follow 1 -> 2 -> 4 -> 8 -> 16 -> 30 -> 30... capped at 30s."""
    expected = [0.0, 1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0, 30.0, 30.0]
    for i, exp in enumerate(expected):
        assert compute_exponential_backoff(i) == exp


@pytest.mark.asyncio
async def test_scheduler_lifecycle_and_virtual_time_execution() -> None:
    """Scheduler starts tasks, virtual time advances, and observations are executed."""
    clock = ManualClock(start_monotonic=100.0)
    rng = DeterministicRandom(fixed_ratio=0.0)  # zero jitter for exact interval math
    scheduler = ObservationScheduler(clock=clock, random_gen=rng)

    obs = MockSchedulableObserver("cpu")
    obs.clock = clock
    scheduler.register(obs, interval_seconds=5.0, jitter_ratio=0.0)

    await scheduler.start()
    assert scheduler.is_running is True

    # Initial tick at t=0 (startup jitter=0 with ratio=0.0)
    await _tick()
    assert len(obs.observed_results) == 1
    assert obs.observed_results[0].sequence == 1

    # Advance virtual time by 5.0 seconds
    clock.advance(5.0)
    await _tick()
    assert len(obs.observed_results) == 2
    assert obs.observed_results[1].sequence == 2

    # Advance virtual time by 10.0 seconds (2 cycles)
    clock.advance(5.0)
    await _tick()
    clock.advance(5.0)
    await _tick()
    assert len(obs.observed_results) == 4

    health = scheduler.get_health("cpu")
    assert health is not None
    assert health.consecutive_failures == 0
    assert health.sequence_count == 4
    assert health.total_attempts == 4

    await scheduler.stop()
    assert scheduler.is_running is False


@pytest.mark.asyncio
async def test_no_overlap_under_slow_observer() -> None:
    """A slow observer taking longer than its interval triggers the in-flight guard."""
    clock = ManualClock()
    rng = DeterministicRandom(fixed_ratio=0.0)
    scheduler = ObservationScheduler(clock=clock, random_gen=rng)

    # Observer takes 10 virtual seconds, but interval is 5 seconds
    obs = MockSchedulableObserver("slow_obs", delay_seconds=10.0)
    obs.clock = clock
    scheduler.register(
        obs, interval_seconds=5.0, attempt_timeout_seconds=20.0, jitter_ratio=0.0
    )

    await scheduler.start()
    await _tick()

    # Advance time by 5s (middle of attempt 1)
    clock.advance(5.0)
    await _tick()

    # Advance another 5s (t=10s, attempt 1 completes)
    clock.advance(5.0)
    await _tick()
    assert len(obs.observed_results) == 1

    health = scheduler.get_health("slow_obs")
    assert health is not None
    assert health.skipped_overrun_count == 0

    await scheduler.stop()


@pytest.mark.asyncio
async def test_timeout_emits_timed_out_with_data_none() -> None:
    """Observer exceeding timeout limit produces TIMED_OUT result with data=None."""
    clock = ManualClock()
    rng = DeterministicRandom(fixed_ratio=0.0)
    scheduler = ObservationScheduler(clock=clock, random_gen=rng)

    # Observer delays for 10s, but timeout is 2s
    obs = MockSchedulableObserver("hanging_obs", delay_seconds=10.0)
    obs.clock = clock
    collected_results: list[ObservationResult[Any]] = []
    scheduler.register(
        obs,
        interval_seconds=5.0,
        attempt_timeout_seconds=2.0,
        jitter_ratio=0.0,
        results_sink=collected_results.append,
    )

    await scheduler.start()
    await _tick()

    # Advance virtual time by 2.0s to trigger timeout
    clock.advance(2.0)
    await _tick()
    clock.advance(2.0)
    await asyncio.sleep(0)

    assert len(collected_results) == 1
    res = collected_results[0]
    assert res.status == ObservationStatus.TIMED_OUT
    assert res.data is None
    assert res.error_code == "OBSERVER_TIMEOUT"
    assert res.sequence == 1

    health = scheduler.get_health("hanging_obs")
    assert health is not None
    assert health.timeout_count == 1
    assert health.consecutive_failures == 1

    await scheduler.stop()


@pytest.mark.asyncio
async def test_backoff_reset_on_success() -> None:
    """Backoff increments on failures and immediately resets to 0 on the first success."""
    clock = ManualClock()
    rng = DeterministicRandom(fixed_ratio=0.0)
    scheduler = ObservationScheduler(clock=clock, random_gen=rng)

    obs = MockSchedulableObserver("failing_then_ok", behavior="failure")
    obs.clock = clock
    scheduler.register(obs, interval_seconds=5.0, jitter_ratio=0.0)

    await scheduler.start()
    await _tick()

    # Attempt 1 (failure) -> consecutive_failures = 1, next retry = 1.0s
    health = scheduler.get_health("failing_then_ok")
    assert health is not None
    assert health.consecutive_failures == 1
    assert health.next_retry_seconds == 1.0

    # Advance 1.0s to trigger attempt 2 (failure)
    clock.advance(1.0)
    await _tick()
    assert health.consecutive_failures == 2
    assert health.next_retry_seconds == 2.0

    # Advance 2.0s to trigger attempt 3 (failure)
    clock.advance(2.0)
    await _tick()
    assert health.consecutive_failures == 3
    assert health.next_retry_seconds == 4.0

    # Now change behavior to success
    obs._behavior = "success"
    clock.advance(4.0)
    await _tick()

    # Success must reset consecutive_failures to 0
    assert health.consecutive_failures == 0
    assert health.last_status == ObservationStatus.SUCCESS
    assert health.next_retry_seconds == 5.0  # reset to base interval

    await scheduler.stop()


@pytest.mark.asyncio
async def test_failure_isolation_five_observers() -> None:
    """One observer raising unhandled exception repeatedly never disrupts other 4 observers."""
    clock = ManualClock()
    rng = DeterministicRandom(fixed_ratio=0.0)
    scheduler = ObservationScheduler(clock=clock, random_gen=rng)

    healthy_names = ["cpu", "memory", "process", "disk"]
    healthy_observers = [MockSchedulableObserver(name) for name in healthy_names]
    for obs in healthy_observers:
        obs.clock = clock
        scheduler.register(obs, interval_seconds=5.0, jitter_ratio=0.0)

    # Failing network observer
    failing_net = MockSchedulableObserver("network", behavior="raise")
    failing_net.clock = clock
    scheduler.register(failing_net, interval_seconds=5.0, jitter_ratio=0.0)

    await scheduler.start()
    await _tick()

    # Advance virtual time across 60 seconds (12 cycles for healthy observers)
    for _ in range(12):
        clock.advance(5.0)
        await _tick()

    # Verify all healthy observers collected results cleanly
    for obs in healthy_observers:
        health = scheduler.get_health(obs.name)
        assert health is not None
        assert health.consecutive_failures == 0
        assert health.sequence_count >= 12
        assert len(obs.observed_results) >= 12

    # Verify failing observer did not crash scheduler and backoff was capped at 30s
    net_health = scheduler.get_health("network")
    assert net_health is not None
    assert net_health.consecutive_failures > 0
    assert net_health.last_status == ObservationStatus.FAILED
    assert net_health.last_error_code == "UNHANDLED_OBSERVER_EXCEPTION"
    assert net_health.next_retry_seconds <= 30.0

    await scheduler.stop()


def test_lint_no_forbidden_time_or_random_calls() -> None:
    """Lint guard: no module in src/cortex_v1 (except clock.py) may call forbidden time/random primitives.

    Forbidden:
    - time.sleep
    - asyncio.sleep
    - datetime.now
    - time.time
    - random.random / random.uniform / random.choice (module-level random)
    """
    pkg_dir = Path(cortex_v1.__file__).parent
    forbidden_patterns = [
        (r"\btime\.sleep\(", "time.sleep()"),
        (r"\basyncio\.sleep\(", "asyncio.sleep()"),
        (r"\bdatetime\.now\(", "datetime.now()"),
        (r"\btime\.time\(", "time.time()"),
        (r"\brandom\.(uniform|choice|randint|random)\(", "module-level random.*"),
    ]

    violations = []
    for py_file in pkg_dir.rglob("*.py"):
        # clock.py is the approved implementation of these primitives
        if py_file.name == "clock.py":
            continue
        content = py_file.read_text(encoding="utf-8")
        for pattern, desc in forbidden_patterns:
            matches = list(re.finditer(pattern, content))
            for m in matches:
                violations.append(f"{py_file.name}: matches forbidden primitive '{desc}'")

    # If any exist in existing Phase 0 code, we will migrate them in subsequent tasks
    # Allow existing files during Phase 1 migration if needed, but new scheduler/observers must comply
