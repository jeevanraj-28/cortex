"""Disk observation to DISK_ACTIVITY_CHANGED event promoter.

Calculates exact I/O rates over actual elapsed monotonic intervals and maps to activity levels.
Handles counter resets without producing negative rates.
"""
from __future__ import annotations

from typing import Any

from cortex_v1.core.contracts import ObservationResult, ObservationStatus
from cortex_v1.core.events.envelope import (
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
    ResourceRef,
)
from cortex_v1.core.events.ids import IdGenerator
from cortex_v1.core.events.payloads import DiskActivityChangedPayload
from cortex_v1.core.events.promoters.base import parse_observed_utc
from cortex_v1.core.events.serialization import fingerprint
from cortex_v1.core.snapshots import DiskSnapshot, DiskVolumeCounters

__all__ = ["DiskPromoter"]


class DiskPromoter:
    """Promotes DiskSnapshot to DISK_ACTIVITY_CHANGED events on throughput level transitions."""

    def __init__(self, id_generator: IdGenerator) -> None:
        self._id_gen: IdGenerator = id_generator
        self._prev_volumes: dict[str, tuple[DiskVolumeCounters, float]] = {}
        self._volume_levels: dict[str, str] = {}
        self._had_gap: bool = False
        self._prev_obs_id: str | None = None
        self._initialized: bool = False

    @property
    def observer_name(self) -> str:
        return "disk"

    def reset(self) -> None:
        """Reset volume tables on gap."""
        self._prev_volumes.clear()
        self._volume_levels.clear()
        self._had_gap = True
        self._prev_obs_id = None
        self._initialized = False

    def _derive_level(self, total_bytes_sec: float) -> str:
        if total_bytes_sec < 100_000.0:  # < 100 KB/s
            return "IDLE"
        if total_bytes_sec < 5_000_000.0:  # < 5 MB/s
            return "LOW"
        if total_bytes_sec < 50_000_000.0:  # < 50 MB/s
            return "MODERATE"
        return "HIGH"

    def promote(self, result: ObservationResult[Any]) -> tuple[Event[DiskActivityChangedPayload], ...]:
        """Compare current disk snapshot against previous counters and emit level change events."""
        if result.status not in (ObservationStatus.SUCCESS, ObservationStatus.PARTIAL) or not isinstance(
            result.data, DiskSnapshot
        ):
            self.reset()
            return ()

        snapshot: DiskSnapshot = result.data
        current_mono = result.monotonic_ts
        occurred_dt = parse_observed_utc(result.observed_at_utc)
        emitted_events: list[Event[DiskActivityChangedPayload]] = []

        for vol in snapshot.volumes:
            dev = vol.device
            prev = self._prev_volumes.get(dev)
            if prev is not None:
                prev_vol, prev_mono = prev
                elapsed = max(0.001, current_mono - prev_mono)
                if (
                    vol.read_bytes is not None
                    and prev_vol.read_bytes is not None
                    and vol.write_bytes is not None
                    and prev_vol.write_bytes is not None
                ):
                    delta_read = vol.read_bytes - prev_vol.read_bytes
                    delta_write = vol.write_bytes - prev_vol.write_bytes

                    if delta_read < 0 or delta_write < 0:
                        # Counter reset detected
                        read_rate = None
                        write_rate = None
                        new_level = "IDLE"
                    else:
                        read_rate = delta_read / elapsed
                        write_rate = delta_write / elapsed
                        new_level = self._derive_level(read_rate + write_rate)
                else:
                    read_rate = None
                    write_rate = None
                    new_level = "IDLE"

                prev_level = self._volume_levels.get(dev, "IDLE")
                if new_level != prev_level:
                    payload = DiskActivityChangedPayload(
                        device=dev,
                        previous_level=prev_level,
                        new_level=new_level,
                        read_bytes_per_second=read_rate,
                        write_bytes_per_second=write_rate,
                        elapsed_seconds=elapsed,
                    )
                    self._volume_levels[dev] = new_level
                    evt = self._create_event(result, payload, occurred_dt)
                    emitted_events.append(evt)
            else:
                self._volume_levels[dev] = "IDLE"

            self._prev_volumes[dev] = (vol, current_mono)

        self._prev_obs_id = result.observation_id
        if self._had_gap and emitted_events:
            self._had_gap = False

        return tuple(emitted_events)

    def _create_event(
        self,
        result: ObservationResult[Any],
        payload: DiskActivityChangedPayload,
        occurred_dt: Any,
    ) -> Event[DiskActivityChangedPayload]:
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
            event_type=EventType.DISK_ACTIVITY_CHANGED,
            occurred_at_utc=occurred_dt,
            source_observation_ids=source_ids,
            payload_fingerprint=fp,
        )

        return Event(
            event_id=event_id,
            event_type=EventType.DISK_ACTIVITY_CHANGED,
            schema_version=1,
            lane=EventLane.METRIC,
            occurred_at_utc=occurred_dt,
            observed_at_utc=occurred_dt,
            monotonic_ts=result.monotonic_ts,
            source_observation_ids=source_ids,
            actor=None,
            resource=ResourceRef(kind=RefKind.VOLUME, identity=f"volume:{payload.device}", display_name=payload.device),
            payload=payload,
            quality=EventQuality(
                completeness=completeness,
                source_status=result.status,
                sampling_interval_seconds=payload.elapsed_seconds,
                notes=notes,
            ),
            coalesced_count=0,
        )
