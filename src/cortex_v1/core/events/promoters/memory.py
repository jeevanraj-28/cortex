"""Memory observation to MEMORY_PRESSURE_CHANGED event promoter.

Derives memory pressure levels (NORMAL, ELEVATED, HIGH, CRITICAL) strictly from
available bytes percentage. Cache is never used as pressure.
"""
from __future__ import annotations

from typing import Any

from cortex_v1.core.contracts import ObservationResult, ObservationStatus
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.ids import IdGenerator
from cortex_v1.core.events.payloads import MemoryPressureChangedPayload
from cortex_v1.core.events.promoters.base import parse_observed_utc
from cortex_v1.core.events.serialization import fingerprint
from cortex_v1.core.snapshots import MemorySnapshot

__all__ = ["MemoryPromoter"]


class MemoryPromoter:
    """Promotes MemorySnapshot to MEMORY_PRESSURE_CHANGED events on level transitions."""

    def __init__(self, id_generator: IdGenerator) -> None:
        self._id_gen: IdGenerator = id_generator
        self._current_level: str = "NORMAL"
        self._had_gap: bool = False
        self._prev_obs_id: str | None = None
        self._initialized: bool = False

    @property
    def observer_name(self) -> str:
        return "memory"

    def reset(self) -> None:
        """Reset internal baseline state on observation gap."""
        self._current_level = "NORMAL"
        self._had_gap = True
        self._prev_obs_id = None
        self._initialized = False

    def _derive_level(self, available_percent: float) -> str:
        if available_percent < 5.0:
            return "CRITICAL"
        if available_percent < 10.0:
            return "HIGH"
        if available_percent < 20.0:
            return "ELEVATED"
        return "NORMAL"

    def promote(self, result: ObservationResult[Any]) -> tuple[Event[MemoryPressureChangedPayload], ...]:
        """Evaluate memory snapshot and emit level change event when pressure level changes."""
        if result.status not in (ObservationStatus.SUCCESS, ObservationStatus.PARTIAL) or not isinstance(
            result.data, MemorySnapshot
        ):
            self.reset()
            return ()

        snapshot: MemorySnapshot = result.data
        if snapshot.total_bytes is None or snapshot.available_bytes is None:
            return ()
        total: int = snapshot.total_bytes
        avail: int = snapshot.available_bytes
        avail_percent: float = (avail / total * 100.0) if total > 0 else 100.0

        new_level = self._derive_level(avail_percent)
        emitted_events: list[Event[MemoryPressureChangedPayload]] = []
        occurred_dt = parse_observed_utc(result.observed_at_utc)

        if not self._initialized:
            self._initialized = True
            # On first reading after start/reset, if level is not NORMAL, emit initial transition
            if new_level != "NORMAL":
                payload = MemoryPressureChangedPayload(
                    previous_level="NORMAL",
                    new_level=new_level,
                    available_bytes=avail,
                    total_bytes=total,
                    available_percent=avail_percent,
                )
                emitted_events.append(self._create_event(result, payload, occurred_dt))
            self._current_level = new_level
        elif new_level != self._current_level:
            payload = MemoryPressureChangedPayload(
                previous_level=self._current_level,
                new_level=new_level,
                available_bytes=avail,
                total_bytes=total,
                available_percent=avail_percent,
            )
            self._current_level = new_level
            emitted_events.append(self._create_event(result, payload, occurred_dt))

        self._prev_obs_id = result.observation_id
        if self._had_gap and emitted_events:
            self._had_gap = False

        return tuple(emitted_events)

    def _create_event(
        self,
        result: ObservationResult[Any],
        payload: MemoryPressureChangedPayload,
        occurred_dt: Any,
    ) -> Event[MemoryPressureChangedPayload]:
        source_ids = (
            (self._prev_obs_id, result.observation_id)
            if self._prev_obs_id and self._prev_obs_id != result.observation_id
            else (result.observation_id,)
        )
        completeness = (
            Completeness.PARTIAL
            if self._had_gap or result.status == ObservationStatus.PARTIAL
            else Completeness.COMPLETE
        )
        notes = ("baseline reset after observation gap",) if self._had_gap else ()
        fp = fingerprint(payload)
        event_id = self._id_gen.new_event_id(
            event_type=EventType.MEMORY_PRESSURE_CHANGED,
            occurred_at_utc=occurred_dt,
            source_observation_ids=source_ids,
            payload_fingerprint=fp,
        )

        return Event(
            event_id=event_id,
            event_type=EventType.MEMORY_PRESSURE_CHANGED,
            schema_version=1,
            lane=EventLane.METRIC,
            occurred_at_utc=occurred_dt,
            observed_at_utc=occurred_dt,
            monotonic_ts=result.monotonic_ts,
            source_observation_ids=source_ids,
            actor=ActorRef(kind=RefKind.SYSTEM, identity="system:memory", display_name="Memory"),
            resource=None,
            payload=payload,
            quality=EventQuality(
                completeness=completeness,
                source_status=result.status,
                sampling_interval_seconds=None,
                notes=notes,
            ),
            coalesced_count=0,
        )
