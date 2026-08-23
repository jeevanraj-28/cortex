"""Event promotion pipeline routing ObservationResults to domain promoters and publishing to the EventBus.

Implements ObservationSink to integrate seamlessly with ObservationScheduler.
"""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cortex_v1.core.selfmon.recursion_guard import RecursionGuard

from cortex_v1.core.contracts import ObservationResult, ObservationStatus
from cortex_v1.core.events.bus import EventBus
from cortex_v1.core.events.envelope import Event
from cortex_v1.core.events.ids import IdGenerator
from cortex_v1.core.events.metric_series import MetricSample, MetricSeriesBuffer
from cortex_v1.core.events.promoters.base import SamplePromoter, parse_observed_utc
from cortex_v1.core.events.promoters.cpu import CpuPromoter
from cortex_v1.core.events.promoters.disk import DiskPromoter
from cortex_v1.core.events.promoters.memory import MemoryPromoter
from cortex_v1.core.events.promoters.network import NetworkPromoter
from cortex_v1.core.events.promoters.process import ProcessPromoter
from cortex_v1.core.snapshots import CpuSnapshot, MemorySnapshot

logger = logging.getLogger("cortex.events.pipeline")

__all__ = ["EventPromotionPipeline"]


class EventPromotionPipeline:
    """Routes ObservationResults to domain promoters and publishes resulting events to the EventBus."""

    def __init__(
        self,
        bus: EventBus,
        id_generator: IdGenerator,
        series_buffer: MetricSeriesBuffer | None = None,
        promoters: dict[str, SamplePromoter] | None = None,
        recursion_guard: RecursionGuard | None = None,
    ) -> None:
        self._bus: EventBus = bus
        self._id_gen: IdGenerator = id_generator
        self._series: MetricSeriesBuffer = series_buffer or MetricSeriesBuffer()
        self._recursion_guard: RecursionGuard | None = recursion_guard


        if promoters is not None:
            self._promoters: dict[str, SamplePromoter] = dict(promoters)
        else:
            self._promoters = {
                "cpu": CpuPromoter(id_generator=self._id_gen),
                "memory": MemoryPromoter(id_generator=self._id_gen),
                "process": ProcessPromoter(id_generator=self._id_gen),
                "network": NetworkPromoter(id_generator=self._id_gen),
                "disk": DiskPromoter(id_generator=self._id_gen),
            }

    @property
    def series_buffer(self) -> MetricSeriesBuffer:
        return self._series

    @property
    def promoters(self) -> dict[str, SamplePromoter]:
        return dict(self._promoters)

    def handle_result(self, result: ObservationResult[Any]) -> None:
        """Process observation result synchronously by scheduling publish tasks on the event loop."""
        events = self.promote_only(result)
        for evt in events:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self._bus.publish(evt))
            except RuntimeError:
                # No running event loop
                pass

    async def handle_result_async(self, result: ObservationResult[Any]) -> tuple[Event[Any], ...]:
        """Process observation result asynchronously and await publication to the EventBus."""
        events = self.promote_only(result)
        for evt in events:
            await self._bus.publish(evt)
        return events

    def promote_only(self, result: ObservationResult[Any]) -> tuple[Event[Any], ...]:
        """Pure synchronous promotion method for testing, replay, and pipeline execution."""
        # 1. Update metric time-series for spike detection
        if result.status in (ObservationStatus.SUCCESS, ObservationStatus.PARTIAL):
            occurred_dt = parse_observed_utc(result.observed_at_utc)
            if isinstance(result.data, CpuSnapshot) and result.data.percent is not None:
                sample = MetricSample(
                    observation_id=result.observation_id,
                    monotonic_ts=result.monotonic_ts,
                    occurred_at_utc=occurred_dt,
                    value=result.data.percent,
                )
                self._series.append("system.cpu.percent", sample)
            elif isinstance(result.data, MemorySnapshot) and result.data.percent is not None:
                sample = MetricSample(
                    observation_id=result.observation_id,
                    monotonic_ts=result.monotonic_ts,
                    occurred_at_utc=occurred_dt,
                    value=result.data.percent,
                )
                self._series.append("system.memory.percent", sample)

        # 2. Route to domain promoter
        promoter = self._promoters.get(result.observer_id)
        if promoter is None:
            return ()

        events = promoter.promote(result)
        if self._recursion_guard is not None:
            filtered: list[Event[Any]] = []
            for evt in events:
                actor_id = evt.actor.identity if evt.actor else None
                if self._recursion_guard.is_self(actor_id):
                    self._recursion_guard.record_suppression()
                else:
                    filtered.append(evt)
            return tuple(filtered)

        return events


    def reset_all(self) -> None:
        """Reset all promoter baselines."""
        for promoter in self._promoters.values():
            promoter.reset()
