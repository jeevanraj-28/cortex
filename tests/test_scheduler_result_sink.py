"""Tests for ObservationScheduler global ObservationSink support and backward compatibility.

Proves:
1. Constructor works without global sink exactly as before.
2. Per-registration results_sink continues receiving results.
3. Global sink receives results when supplied.
4. Both sinks can concurrently receive the same result.
5. Failures from global sink do not break observer loop or health tracking.
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest

from cortex_v1.core.clock import DeterministicRandom, ManualClock
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.scheduler import (
    ObservationScheduler,
    ObservationSink,
)


class MockObserver:
    def __init__(self, name: str = "cpu") -> None:
        self._name = name
        self._seq = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return "1.0.0"

    async def observe_async(self) -> ObservationResult[Any]:
        self._seq += 1
        return ObservationResult(
            observation_id=f"obs-{self._seq}",
            observer_id=self._name,
            observer_version="1.0.0",
            sequence=self._seq,
            observed_at_utc="2026-08-23T12:00:00+00:00",
            monotonic_ts=1000.0 + self._seq,
            duration_ms=1.0,
            status=ObservationStatus.SUCCESS,
            data={"value": self._seq},
            quality=ObservationQuality(completeness=1.0),
            capability_status=CapabilityStatus.SUPPORTED,
            mechanism="mock",
        )

    def make_fallback_result(
        self,
        status: ObservationStatus,
        error_code: str,
        error_detail: str | None = None,
        duration_ms: float = 0.0,
    ) -> ObservationResult[Any]:
        self._seq += 1
        return ObservationResult(
            observation_id=f"obs-{self._seq}",
            observer_id=self._name,
            observer_version="1.0.0",
            sequence=self._seq,
            observed_at_utc="2026-08-23T12:00:00+00:00",
            monotonic_ts=1000.0,
            duration_ms=duration_ms,
            status=status,
            data=None,
            quality=ObservationQuality(completeness=0.0),
            capability_status=CapabilityStatus.SUPPORTED,
            mechanism="mock",
            error_code=error_code,
            error_detail=error_detail,
        )


class RecordingSink(ObservationSink):
    def __init__(self) -> None:
        self.received: list[ObservationResult[Any]] = []

    def handle_result(self, result: ObservationResult[Any]) -> None:
        self.received.append(result)


class FailingSink(ObservationSink):
    def handle_result(self, result: ObservationResult[Any]) -> None:
        raise RuntimeError("Sink destination failed")


async def _tick() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_scheduler_without_global_sink_behaves_identically() -> None:
    clock = ManualClock(start_monotonic=100.0)
    random_gen = DeterministicRandom(fixed_ratio=0.0)
    scheduler = ObservationScheduler(clock=clock, random_gen=random_gen)
    assert scheduler.result_sink is None

    obs = MockObserver("cpu")
    per_reg_received: list[ObservationResult[Any]] = []
    scheduler.register(
        obs,
        interval_seconds=1.0,
        jitter_ratio=0.0,
        results_sink=lambda res: per_reg_received.append(res),
    )

    await scheduler.start()
    await _tick()
    await scheduler.stop()

    assert len(per_reg_received) >= 1
    assert per_reg_received[0].status == ObservationStatus.SUCCESS


@pytest.mark.asyncio
async def test_scheduler_with_global_sink_receives_results() -> None:
    clock = ManualClock(start_monotonic=100.0)
    random_gen = DeterministicRandom(fixed_ratio=0.0)
    global_sink = RecordingSink()
    scheduler = ObservationScheduler(
        clock=clock,
        random_gen=random_gen,
        result_sink=global_sink,
    )
    assert scheduler.result_sink is global_sink

    obs = MockObserver("disk")
    scheduler.register(obs, interval_seconds=1.0, jitter_ratio=0.0)

    await scheduler.start()
    await _tick()
    await scheduler.stop()

    assert len(global_sink.received) >= 1
    assert global_sink.received[0].observer_id == "disk"


@pytest.mark.asyncio
async def test_scheduler_both_sinks_receive_same_result() -> None:
    clock = ManualClock(start_monotonic=100.0)
    random_gen = DeterministicRandom(fixed_ratio=0.0)
    global_sink = RecordingSink()
    scheduler = ObservationScheduler(
        clock=clock,
        random_gen=random_gen,
        result_sink=global_sink,
    )

    per_reg_received: list[ObservationResult[Any]] = []
    obs = MockObserver("memory")
    scheduler.register(
        obs,
        interval_seconds=1.0,
        jitter_ratio=0.0,
        results_sink=lambda res: per_reg_received.append(res),
    )

    await scheduler.start()
    await _tick()
    await scheduler.stop()

    assert len(global_sink.received) >= 1
    assert len(per_reg_received) >= 1
    assert global_sink.received[0].observation_id == per_reg_received[0].observation_id


@pytest.mark.asyncio
async def test_scheduler_global_sink_failure_is_isolated() -> None:
    clock = ManualClock(start_monotonic=100.0)
    random_gen = DeterministicRandom(fixed_ratio=0.0)
    failing_sink = FailingSink()
    scheduler = ObservationScheduler(
        clock=clock,
        random_gen=random_gen,
        result_sink=failing_sink,
    )

    per_reg_received: list[ObservationResult[Any]] = []
    obs = MockObserver("network")
    scheduler.register(
        obs,
        interval_seconds=1.0,
        jitter_ratio=0.0,
        results_sink=lambda res: per_reg_received.append(res),
    )

    await scheduler.start()
    await _tick()
    await scheduler.stop()

    # Per-reg sink still got the result
    assert len(per_reg_received) >= 1
    # Health remains normal (sink failure did not count as observer failure)
    health = scheduler.get_health("network")
    assert health is not None
    assert health.consecutive_failures == 0
