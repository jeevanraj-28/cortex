"""Process observation to PROCESS_STARTED and PROCESS_EXITED event promoter.

Tracks process identity as (pid, create_time_epoch), gracefully handling PID reuse.
Exit codes are reported as None with NOT_OBSERVABLE for non-child processes.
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
from cortex_v1.core.events.payloads import (
    ProcessExitedPayload,
    ProcessStartedPayload,
)
from cortex_v1.core.events.promoters.base import parse_observed_utc
from cortex_v1.core.events.serialization import fingerprint
from cortex_v1.core.snapshots import ProcessEntry, ProcessSnapshot

__all__ = ["ProcessPromoter"]


class ProcessPromoter:
    """Promotes ProcessSnapshot to PROCESS_STARTED and PROCESS_EXITED events."""

    def __init__(self, id_generator: IdGenerator) -> None:
        self._id_gen: IdGenerator = id_generator
        self._active_processes: dict[tuple[int, float], tuple[ProcessEntry, float]] = {}
        self._had_gap: bool = False
        self._prev_obs_id: str | None = None
        self._initialized: bool = False

    @property
    def observer_name(self) -> str:
        return "process"

    def reset(self) -> None:
        """Reset internal process table after observation gap."""
        self._active_processes.clear()
        self._had_gap = True
        self._prev_obs_id = None
        self._initialized = False

    def promote(
        self,
        result: ObservationResult[Any],
    ) -> tuple[Event[ProcessStartedPayload | ProcessExitedPayload], ...]:
        """Compare current process snapshot against active table and emit lifecycle events."""
        if result.status not in (ObservationStatus.SUCCESS, ObservationStatus.PARTIAL) or not isinstance(
            result.data, ProcessSnapshot
        ):
            self.reset()
            return ()

        snapshot: ProcessSnapshot = result.data
        current_mono = result.monotonic_ts
        occurred_dt = parse_observed_utc(result.observed_at_utc)

        current_map: dict[tuple[int, float], ProcessEntry] = {
            (p.pid, p.create_time_epoch if p.create_time_epoch is not None else 0.0): p
            for p in snapshot.processes
        }

        emitted_events: list[Event[Any]] = []

        if not self._initialized:
            # Establish initial baseline
            self._initialized = True
            for key, entry in current_map.items():
                self._active_processes[key] = (entry, current_mono)
            self._prev_obs_id = result.observation_id
            return ()

        # 1. Detect exited processes
        for key, (old_entry, first_seen_mono) in list(self._active_processes.items()):
            if key not in current_map:
                lifetime = max(0.0, current_mono - first_seen_mono)
                create_time = old_entry.create_time_epoch if old_entry.create_time_epoch is not None else 0.0
                exited_payload = ProcessExitedPayload(
                    image_name=old_entry.name,
                    pid=old_entry.pid,
                    create_time_epoch=create_time,
                    exit_code=None,
                    exit_code_availability="NOT_OBSERVABLE",
                    observed_lifetime_seconds=lifetime,
                )
                evt_exited: Event[ProcessExitedPayload] = self._create_exited_event(result, exited_payload, occurred_dt)
                emitted_events.append(evt_exited)
                del self._active_processes[key]

        # 2. Detect started processes
        for key, entry in current_map.items():
            if key not in self._active_processes:
                create_time = entry.create_time_epoch if entry.create_time_epoch is not None else 0.0
                started_payload = ProcessStartedPayload(
                    image_name=entry.name,
                    pid=entry.pid,
                    create_time_epoch=create_time,
                    command_line=None,
                    username=entry.username,
                    parent_pid=entry.ppid,
                    parent_create_time_epoch=None,
                )
                evt_started: Event[ProcessStartedPayload] = self._create_started_event(result, started_payload, occurred_dt)
                emitted_events.append(evt_started)
                self._active_processes[key] = (entry, current_mono)

        self._prev_obs_id = result.observation_id
        if self._had_gap and emitted_events:
            self._had_gap = False

        return tuple(emitted_events)

    def _create_started_event(
        self,
        result: ObservationResult[Any],
        payload: ProcessStartedPayload,
        occurred_dt: Any,
    ) -> Event[ProcessStartedPayload]:
        source_ids = (result.observation_id,)
        completeness = (
            Completeness.PARTIAL
            if self._had_gap or result.status == ObservationStatus.PARTIAL
            else Completeness.COMPLETE
        )
        notes = ("baseline reset after observation gap",) if self._had_gap else ()
        fp = fingerprint(payload)
        event_id = self._id_gen.new_event_id(
            event_type=EventType.PROCESS_STARTED,
            occurred_at_utc=occurred_dt,
            source_observation_ids=source_ids,
            payload_fingerprint=fp,
        )

        return Event(
            event_id=event_id,
            event_type=EventType.PROCESS_STARTED,
            schema_version=1,
            lane=EventLane.CRITICAL,
            occurred_at_utc=occurred_dt,
            observed_at_utc=occurred_dt,
            monotonic_ts=result.monotonic_ts,
            source_observation_ids=source_ids,
            actor=ActorRef(
                kind=RefKind.PROCESS,
                identity=f"pid:{payload.pid}@{payload.create_time_epoch:.6f}",
                display_name=payload.image_name,
            ),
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

    def _create_exited_event(
        self,
        result: ObservationResult[Any],
        payload: ProcessExitedPayload,
        occurred_dt: Any,
    ) -> Event[ProcessExitedPayload]:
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
            event_type=EventType.PROCESS_EXITED,
            occurred_at_utc=occurred_dt,
            source_observation_ids=source_ids,
            payload_fingerprint=fp,
        )

        return Event(
            event_id=event_id,
            event_type=EventType.PROCESS_EXITED,
            schema_version=1,
            lane=EventLane.CRITICAL,
            occurred_at_utc=occurred_dt,
            observed_at_utc=occurred_dt,
            monotonic_ts=result.monotonic_ts,
            source_observation_ids=source_ids,
            actor=ActorRef(
                kind=RefKind.PROCESS,
                identity=f"pid:{payload.pid}@{payload.create_time_epoch:.6f}",
                display_name=payload.image_name,
            ),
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
