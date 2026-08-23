"""Event envelope, enums, registries, refs, and quality types.

Defines the versioned, immutable, provenance-carrying Event[TPayload]
dataclass and its supporting types. An Event cannot be constructed
without valid provenance (source_observation_ids >= 1).
"""
from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Generic, TypeVar

from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    DiskActivityChangedPayload,
    MemoryPressureChangedPayload,
    NetworkConnectionClosedPayload,
    NetworkConnectionOpenedPayload,
    ProcessExitedPayload,
    ProcessStartedPayload,
)

__all__ = [
    "EventLane",
    "EventType",
    "EVENT_LANES",
    "EVENT_SCHEMA_VERSIONS",
    "EVENT_PAYLOAD_TYPES",
    "RefKind",
    "ActorRef",
    "ResourceRef",
    "Completeness",
    "EventQuality",
    "Event",
]

TPayload = TypeVar("TPayload")


# ---------------------------------------------------------------------------
# Event classification enums
# ---------------------------------------------------------------------------


class EventLane(str, Enum):
    """Traffic lane determining overflow and delivery semantics."""

    CRITICAL = "critical"  # lifecycle facts; loss must be impossible or loudly counted
    METRIC = "metric"      # state changes; may be coalesced, never silently lost


class EventType(str, Enum):
    """All event types produced by Phase 2 promoters."""

    PROCESS_STARTED = "process.started"
    PROCESS_EXITED = "process.exited"
    NETWORK_CONNECTION_OPENED = "network.connection.opened"
    NETWORK_CONNECTION_CLOSED = "network.connection.closed"
    CPU_THRESHOLD_CROSSED = "cpu.threshold.crossed"
    MEMORY_PRESSURE_CHANGED = "memory.pressure.changed"
    DISK_ACTIVITY_CHANGED = "disk.activity.changed"


# ---------------------------------------------------------------------------
# Registries — parametrized test asserts completeness
# ---------------------------------------------------------------------------

EVENT_LANES: Mapping[EventType, EventLane] = {
    EventType.PROCESS_STARTED: EventLane.CRITICAL,
    EventType.PROCESS_EXITED: EventLane.CRITICAL,
    EventType.NETWORK_CONNECTION_OPENED: EventLane.CRITICAL,
    EventType.NETWORK_CONNECTION_CLOSED: EventLane.CRITICAL,
    EventType.CPU_THRESHOLD_CROSSED: EventLane.METRIC,
    EventType.MEMORY_PRESSURE_CHANGED: EventLane.METRIC,
    EventType.DISK_ACTIVITY_CHANGED: EventLane.METRIC,
}

EVENT_SCHEMA_VERSIONS: Mapping[EventType, int] = {
    EventType.PROCESS_STARTED: 1,
    EventType.PROCESS_EXITED: 1,
    EventType.NETWORK_CONNECTION_OPENED: 1,
    EventType.NETWORK_CONNECTION_CLOSED: 1,
    EventType.CPU_THRESHOLD_CROSSED: 1,
    EventType.MEMORY_PRESSURE_CHANGED: 1,
    EventType.DISK_ACTIVITY_CHANGED: 1,
}

EVENT_PAYLOAD_TYPES: Mapping[EventType, type] = {
    EventType.PROCESS_STARTED: ProcessStartedPayload,
    EventType.PROCESS_EXITED: ProcessExitedPayload,
    EventType.NETWORK_CONNECTION_OPENED: NetworkConnectionOpenedPayload,
    EventType.NETWORK_CONNECTION_CLOSED: NetworkConnectionClosedPayload,
    EventType.CPU_THRESHOLD_CROSSED: CpuThresholdCrossedPayload,
    EventType.MEMORY_PRESSURE_CHANGED: MemoryPressureChangedPayload,
    EventType.DISK_ACTIVITY_CHANGED: DiskActivityChangedPayload,
}


# ---------------------------------------------------------------------------
# Reference types
# ---------------------------------------------------------------------------


class RefKind(str, Enum):
    """Kind of entity an ActorRef or ResourceRef points to."""

    PROCESS = "process"
    SYSTEM = "system"
    NIC = "nic"
    VOLUME = "volume"
    ENDPOINT = "endpoint"


@dataclass(frozen=True, slots=True)
class ActorRef:
    """Reference to the actor (originator) of an event.

    For processes, identity is ALWAYS f"pid:{pid}@{create_time_epoch:.6f}"
    — never a bare PID.
    """

    kind: RefKind
    identity: str
    display_name: str | None  # None means genuinely not readable, not "unknown"


@dataclass(frozen=True, slots=True)
class ResourceRef:
    """Reference to the resource affected by an event."""

    kind: RefKind
    identity: str
    display_name: str | None


# ---------------------------------------------------------------------------
# Quality metadata
# ---------------------------------------------------------------------------


class Completeness(str, Enum):
    """Data completeness of an event's payload."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    DEGRADED = "degraded"


@dataclass(frozen=True, slots=True)
class EventQuality:
    """Quality metadata for an event, derived from the source observation."""

    completeness: Completeness
    source_status: ObservationStatus  # reuse Phase 1 enum
    sampling_interval_seconds: float | None  # None when not derivable
    notes: tuple[str, ...]  # e.g. ("baseline reset after observation gap",)


# ---------------------------------------------------------------------------
# The Event envelope
# ---------------------------------------------------------------------------


def _has_nan_or_inf(obj: object) -> bool:
    """Recursively check for NaN or Inf in numeric fields of a dataclass."""
    if isinstance(obj, float):
        return math.isnan(obj) or math.isinf(obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        for f in dataclasses.fields(obj):
            val = getattr(obj, f.name)
            if _has_nan_or_inf(val):
                return True
    if isinstance(obj, (tuple, list)):
        return any(_has_nan_or_inf(item) for item in obj)
    return False


@dataclass(frozen=True, slots=True)
class Event(Generic[TPayload]):
    """Versioned, immutable, provenance-carrying event envelope.

    An Event cannot be constructed without valid provenance
    (source_observation_ids must have len >= 1). Lane, schema version,
    and payload type are validated against the registries.
    """

    event_id: str
    event_type: EventType
    schema_version: int
    lane: EventLane
    occurred_at_utc: datetime      # tz-aware UTC; best estimate of when it happened
    observed_at_utc: datetime      # tz-aware UTC; when Cortex saw it
    monotonic_ts: float            # for ordering/duration; never for display
    source_observation_ids: tuple[str, ...]  # INVARIANT: len >= 1
    actor: ActorRef | None
    resource: ResourceRef | None
    payload: TPayload
    quality: EventQuality
    coalesced_count: int           # 0 = never coalesced; incremented by the bus

    def __post_init__(self) -> None:
        # 1. Provenance
        if len(self.source_observation_ids) < 1:
            raise ValueError(
                "source_observation_ids must have len >= 1 — "
                "an event without provenance is not an event"
            )

        # 2. Lane matches registry
        expected_lane = EVENT_LANES.get(self.event_type)
        if expected_lane is not None and self.lane != expected_lane:
            raise ValueError(
                f"lane mismatch: {self.event_type.value} requires "
                f"{expected_lane.value}, got {self.lane.value}"
            )

        # 3. Schema version matches registry
        expected_version = EVENT_SCHEMA_VERSIONS.get(self.event_type)
        if expected_version is not None and self.schema_version != expected_version:
            raise ValueError(
                f"schema_version mismatch: {self.event_type.value} requires "
                f"{expected_version}, got {self.schema_version}"
            )

        # 4. Payload type matches registry
        expected_type = EVENT_PAYLOAD_TYPES.get(self.event_type)
        if expected_type is not None and type(self.payload) is not expected_type:
            raise ValueError(
                f"payload type mismatch: {self.event_type.value} requires "
                f"{expected_type.__name__}, got {type(self.payload).__name__}"
            )

        # 5. Both datetimes are tz-aware and UTC
        if self.occurred_at_utc.tzinfo is None:
            raise ValueError(
                "occurred_at_utc must be timezone-aware (got naive datetime)"
            )
        if self.observed_at_utc.tzinfo is None:
            raise ValueError(
                "observed_at_utc must be timezone-aware (got naive datetime)"
            )

        # 6. Causality: occurred <= observed
        if self.occurred_at_utc > self.observed_at_utc:
            raise ValueError(
                "occurred_at_utc must be <= observed_at_utc "
                f"(got {self.occurred_at_utc} > {self.observed_at_utc})"
            )

        # 7. Monotonic timestamp non-negative
        if self.monotonic_ts < 0.0:
            raise ValueError(
                f"monotonic_ts must be >= 0.0, got {self.monotonic_ts}"
            )

        # 8. Coalesced count non-negative
        if self.coalesced_count < 0:
            raise ValueError(
                f"coalesced_count must be >= 0, got {self.coalesced_count}"
            )

        # 9. Event ID non-empty
        if not self.event_id:
            raise ValueError("event_id must be non-empty")

        # 10. No NaN or Inf in numeric payload fields
        if _has_nan_or_inf(self.payload):
            raise ValueError(
                "payload contains nan or inf in a numeric field"
            )
