"""Tests for EventPromotionPipeline routing, bus publishing, and replay determinism.
"""
from __future__ import annotations

from typing import Any

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.events.bus import (
    EventBus,
    OverflowPolicy,
    SubscriptionOptions,
)
from cortex_v1.core.events.envelope import Event, EventLane
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.events.metric_series import MetricSeriesBuffer
from cortex_v1.core.events.pipeline import EventPromotionPipeline
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.snapshots import CpuSnapshot


def _make_cpu_result(seq: int, percent: float, mono: float) -> ObservationResult[Any]:
    return ObservationResult(
        observation_id=f"obs-cpu-{seq}",
        observer_id="cpu",
        observer_version="1.0.0",
        sequence=seq,
        observed_at_utc="2026-08-23T12:00:00+00:00",
        monotonic_ts=mono,
        duration_ms=1.0,
        status=ObservationStatus.SUCCESS,
        data=CpuSnapshot(percent=percent, core_count=4, per_core_percent=(percent,)),
        quality=ObservationQuality(completeness=1.0),
        capability_status=CapabilityStatus.SUPPORTED,
        mechanism="mock.cpu",
    )


@pytest.mark.asyncio
async def test_pipeline_routes_by_observer_name_and_publishes_to_bus() -> None:
    clock = ManualClock()
    bus = EventBus(clock=clock)
    id_gen = SequentialIdGenerator()
    series = MetricSeriesBuffer(max_samples_per_key=10, max_keys=10)

    pipeline = EventPromotionPipeline(
        bus=bus,
        id_generator=id_gen,
        series_buffer=series,
    )

    received: list[Event[Any]] = []
    sub_opts = SubscriptionOptions(
        subscriber_id="sub_test",
        lanes=frozenset([EventLane.METRIC]),
        event_types=None,
        queue_maxsize=10,
        overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
        max_consecutive_failures=3,
    )
    bus.subscribe(sub_opts, lambda evt: received.append(evt))
    await bus.start()

    # Pass 2 high CPU observations to trigger CPU_THRESHOLD_CROSSED
    await pipeline.handle_result_async(_make_cpu_result(1, 90.0, 1000.0))
    await pipeline.handle_result_async(_make_cpu_result(2, 90.0, 1005.0))

    await bus.drain(timeout=1.0)
    await bus.stop()

    assert len(received) == 1
    assert received[0].lane == EventLane.METRIC
    # Also verify metric sample was recorded in series buffer
    samples = series.recent("system.cpu.percent", limit=5)
    assert len(samples) == 2


def test_pipeline_is_deterministic_for_identical_input_sequence() -> None:
    results = [
        _make_cpu_result(1, 90.0, 1000.0),
        _make_cpu_result(2, 90.0, 1005.0),
        _make_cpu_result(3, 50.0, 1010.0),
        _make_cpu_result(4, 50.0, 1015.0),
    ]

    def run_pipeline() -> list[str]:
        clock = ManualClock()
        bus = EventBus(clock=clock)
        id_gen = SequentialIdGenerator()
        series = MetricSeriesBuffer(max_samples_per_key=10, max_keys=10)
        pipeline = EventPromotionPipeline(
            bus=bus,
            id_generator=id_gen,
            series_buffer=series,
        )
        all_events: list[str] = []
        for r in results:
            evts = pipeline.promote_only(r)
            for e in evts:
                all_events.append(canonical_json(e))
        return all_events

    run1 = run_pipeline()
    run2 = run_pipeline()
    assert run1 == run2
    assert len(run1) == 2  # 1 ENTERED, 1 EXITED
