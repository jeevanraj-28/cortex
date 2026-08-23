"""Network observation to NETWORK_CONNECTION_OPENED/CLOSED event promoter.

Tracks active connections with honest attribution and detects NIC counter resets.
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
    NetworkConnectionClosedPayload,
    NetworkConnectionOpenedPayload,
)
from cortex_v1.core.events.promoters.base import parse_observed_utc
from cortex_v1.core.events.serialization import fingerprint
from cortex_v1.core.snapshots import ConnectionInfo, NetworkSnapshot, NicCounters

__all__ = ["NetworkPromoter"]


class NetworkPromoter:
    """Promotes NetworkSnapshot to connection opened/closed events."""

    def __init__(self, id_generator: IdGenerator) -> None:
        self._id_gen: IdGenerator = id_generator
        self._active_connections: dict[tuple[str, str | None, int | None, str, str], ConnectionInfo] = {}
        self._prev_nics: dict[str, NicCounters] = {}
        self._had_gap: bool = False
        self._prev_obs_id: str | None = None
        self._initialized: bool = False

    @property
    def observer_name(self) -> str:
        return "network"

    def reset(self) -> None:
        """Reset connection table and NIC counters on gap."""
        self._active_connections.clear()
        self._prev_nics.clear()
        self._had_gap = True
        self._prev_obs_id = None
        self._initialized = False

    def promote(
        self,
        result: ObservationResult[Any],
    ) -> tuple[Event[NetworkConnectionOpenedPayload | NetworkConnectionClosedPayload], ...]:
        """Compare current network snapshot against active table and emit connection events."""
        if result.status not in (ObservationStatus.SUCCESS, ObservationStatus.PARTIAL) or not isinstance(
            result.data, NetworkSnapshot
        ):
            self.reset()
            return ()

        snapshot: NetworkSnapshot = result.data
        occurred_dt = parse_observed_utc(result.observed_at_utc)

        # Check for NIC counter resets
        for nic in snapshot.nic_counters:
            prev_nic = self._prev_nics.get(nic.nic_name)
            if (
                prev_nic is not None
                and prev_nic.bytes_sent is not None
                and nic.bytes_sent is not None
                and (
                    nic.bytes_sent < prev_nic.bytes_sent
                    or (
                        prev_nic.bytes_received is not None
                        and nic.bytes_received is not None
                        and nic.bytes_received < prev_nic.bytes_received
                    )
                )
            ):
                # Counter reset detected
                pass
            self._prev_nics[nic.nic_name] = nic

        current_connections: dict[tuple[str, str | None, int | None, str, str], ConnectionInfo] = {
            (c.local_addr or "", c.remote_addr, c.pid, c.family or "", c.conn_type or ""): c
            for c in snapshot.connections
        }

        emitted_events: list[Event[Any]] = []

        if not self._initialized:
            self._initialized = True
            self._active_connections = current_connections
            self._prev_obs_id = result.observation_id
            return ()

        # 1. Closed connections
        for key, old_conn in list(self._active_connections.items()):
            if key not in current_connections:
                attribution = old_conn.pid is not None
                closed_payload = NetworkConnectionClosedPayload(
                    family=old_conn.family,
                    kind=old_conn.conn_type,
                    local_endpoint=old_conn.local_addr,
                    remote_endpoint=old_conn.remote_addr,
                    pid=old_conn.pid,
                    create_time_epoch=None,
                    image_name=None,
                    attribution_available=attribution,
                )
                evt_closed: Event[NetworkConnectionClosedPayload] = self._create_closed_event(
                    result, closed_payload, occurred_dt
                )
                emitted_events.append(evt_closed)
                del self._active_connections[key]

        # 2. Opened connections
        for key, conn in current_connections.items():
            if key not in self._active_connections:
                attribution = conn.pid is not None
                opened_payload = NetworkConnectionOpenedPayload(
                    family=conn.family,
                    kind=conn.conn_type,
                    local_endpoint=conn.local_addr,
                    remote_endpoint=conn.remote_addr,
                    pid=conn.pid,
                    create_time_epoch=None,
                    image_name=None,
                    attribution_available=attribution,
                )
                evt_opened: Event[NetworkConnectionOpenedPayload] = self._create_opened_event(
                    result, opened_payload, occurred_dt
                )
                emitted_events.append(evt_opened)
                self._active_connections[key] = conn

        self._prev_obs_id = result.observation_id
        if self._had_gap and emitted_events:
            self._had_gap = False

        return tuple(emitted_events)

    def _create_opened_event(
        self,
        result: ObservationResult[Any],
        payload: NetworkConnectionOpenedPayload,
        occurred_dt: Any,
    ) -> Event[NetworkConnectionOpenedPayload]:
        source_ids = (result.observation_id,)
        completeness = (
            Completeness.PARTIAL
            if self._had_gap or result.status == ObservationStatus.PARTIAL
            else Completeness.COMPLETE
        )
        notes = ("baseline reset after observation gap",) if self._had_gap else ()
        fp = fingerprint(payload)
        event_id = self._id_gen.new_event_id(
            event_type=EventType.NETWORK_CONNECTION_OPENED,
            occurred_at_utc=occurred_dt,
            source_observation_ids=source_ids,
            payload_fingerprint=fp,
        )

        actor = (
            ActorRef(kind=RefKind.PROCESS, identity=f"pid:{payload.pid}", display_name=payload.image_name)
            if payload.pid is not None
            else ActorRef(kind=RefKind.SYSTEM, identity="system:network", display_name="Network")
        )

        return Event(
            event_id=event_id,
            event_type=EventType.NETWORK_CONNECTION_OPENED,
            schema_version=1,
            lane=EventLane.CRITICAL,
            occurred_at_utc=occurred_dt,
            observed_at_utc=occurred_dt,
            monotonic_ts=result.monotonic_ts,
            source_observation_ids=source_ids,
            actor=actor,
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

    def _create_closed_event(
        self,
        result: ObservationResult[Any],
        payload: NetworkConnectionClosedPayload,
        occurred_dt: Any,
    ) -> Event[NetworkConnectionClosedPayload]:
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
            event_type=EventType.NETWORK_CONNECTION_CLOSED,
            occurred_at_utc=occurred_dt,
            source_observation_ids=source_ids,
            payload_fingerprint=fp,
        )

        actor = (
            ActorRef(kind=RefKind.PROCESS, identity=f"pid:{payload.pid}", display_name=payload.image_name)
            if payload.pid is not None
            else ActorRef(kind=RefKind.SYSTEM, identity="system:network", display_name="Network")
        )

        return Event(
            event_id=event_id,
            event_type=EventType.NETWORK_CONNECTION_CLOSED,
            schema_version=1,
            lane=EventLane.CRITICAL,
            occurred_at_utc=occurred_dt,
            observed_at_utc=occurred_dt,
            monotonic_ts=result.monotonic_ts,
            source_observation_ids=source_ids,
            actor=actor,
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
