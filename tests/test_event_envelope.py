"""Tests for Event envelope, typed payloads, and registry completeness.

Each test catches a specific class of bug documented in the test name.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.events.envelope import (
    EVENT_LANES,
    EVENT_PAYLOAD_TYPES,
    EVENT_SCHEMA_VERSIONS,
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    ResourceRef,
)
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    ProcessStartedPayload,
)


def _make_event(
    *,
    event_id: str = "evt-001",
    event_type: EventType = EventType.PROCESS_STARTED,
    schema_version: int = 1,
    lane: EventLane = EventLane.CRITICAL,
    occurred_at_utc: datetime | None = None,
    observed_at_utc: datetime | None = None,
    monotonic_ts: float = 1000.0,
    source_observation_ids: tuple[str, ...] = ("obs-001",),
    actor: ActorRef | None = None,
    resource: ResourceRef | None = None,
    payload: object | None = None,
    quality: EventQuality | None = None,
    coalesced_count: int = 0,
) -> Event[object]:
    """Helper to construct a valid Event with sensible defaults."""
    if occurred_at_utc is None:
        occurred_at_utc = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    if observed_at_utc is None:
        observed_at_utc = datetime(2026, 8, 23, 12, 0, 1, tzinfo=UTC)
    if payload is None:
        payload = ProcessStartedPayload(
            image_name="python.exe",
            pid=1234,
            create_time_epoch=1692700000.0,
            command_line=None,
            username=None,
            parent_pid=None,
            parent_create_time_epoch=None,
        )
    if quality is None:
        quality = EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=5.0,
            notes=(),
        )
    return Event(
        event_id=event_id,
        event_type=event_type,
        schema_version=schema_version,
        lane=lane,
        occurred_at_utc=occurred_at_utc,
        observed_at_utc=observed_at_utc,
        monotonic_ts=monotonic_ts,
        source_observation_ids=source_observation_ids,
        actor=actor,
        resource=resource,
        payload=payload,
        quality=quality,
        coalesced_count=coalesced_count,
    )


# ---------------------------------------------------------------------------
# Invariant tests
# ---------------------------------------------------------------------------


def test_event_rejects_empty_source_observation_ids() -> None:
    """An event without provenance is not an event."""
    with pytest.raises(ValueError, match="source_observation_ids"):
        _make_event(source_observation_ids=())


def test_event_rejects_lane_mismatch() -> None:
    """Wrong lane for type must be caught at construction."""
    with pytest.raises(ValueError, match="lane"):
        _make_event(
            event_type=EventType.PROCESS_STARTED,
            lane=EventLane.METRIC,  # should be CRITICAL
        )


def test_event_rejects_schema_version_mismatch() -> None:
    """Drifted schema version must be caught."""
    with pytest.raises(ValueError, match="schema_version"):
        _make_event(schema_version=99)


def test_event_rejects_wrong_payload_type_for_event_type() -> None:
    """Registry/payload mismatch must be caught."""
    wrong_payload = CpuThresholdCrossedPayload(
        direction="ENTERED",
        threshold_percent=85.0,
        actual_percent=90.0,
        consecutive_samples=3,
    )
    with pytest.raises(ValueError, match="payload"):
        _make_event(
            event_type=EventType.PROCESS_STARTED,
            payload=wrong_payload,
        )


def test_event_rejects_naive_datetime() -> None:
    """Timezone-naive timestamps must be rejected."""
    naive_dt = datetime(2026, 8, 23, 12, 0, 0)  # no tzinfo
    with pytest.raises(ValueError, match="occurred_at_utc"):
        _make_event(occurred_at_utc=naive_dt)


def test_event_rejects_occurred_after_observed() -> None:
    """Causality inversion in timestamps must be caught."""
    early = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    late = datetime(2026, 8, 23, 12, 0, 5, tzinfo=UTC)
    with pytest.raises(ValueError, match="occurred_at_utc"):
        _make_event(occurred_at_utc=late, observed_at_utc=early)


def test_event_rejects_nan_or_inf_in_payload() -> None:
    """Poisoned floats in payload fields must be caught."""
    bad_payload = CpuThresholdCrossedPayload(
        direction="ENTERED",
        threshold_percent=85.0,
        actual_percent=float("nan"),
        consecutive_samples=3,
    )
    with pytest.raises(ValueError, match="nan|inf"):
        _make_event(
            event_type=EventType.CPU_THRESHOLD_CROSSED,
            lane=EventLane.METRIC,
            payload=bad_payload,
        )

    bad_payload_inf = CpuThresholdCrossedPayload(
        direction="ENTERED",
        threshold_percent=85.0,
        actual_percent=float("inf"),
        consecutive_samples=3,
    )
    with pytest.raises(ValueError, match="nan|inf"):
        _make_event(
            event_type=EventType.CPU_THRESHOLD_CROSSED,
            lane=EventLane.METRIC,
            payload=bad_payload_inf,
        )


def test_event_is_frozen_and_hashable() -> None:
    """Events must be immutable and usable in sets/dicts."""
    event = _make_event()
    with pytest.raises(AttributeError):
        event.event_id = "modified"  # type: ignore[misc]
    # Must be hashable
    {event}
    hash(event)


# ---------------------------------------------------------------------------
# Registry completeness
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("event_type", list(EventType), ids=lambda t: t.value)
def test_every_event_type_has_lane_version_and_payload_registered(
    event_type: EventType,
) -> None:
    """Registry drift: every EventType must have lane, version, and payload registered."""
    assert event_type in EVENT_LANES, f"{event_type} missing from EVENT_LANES"
    assert event_type in EVENT_SCHEMA_VERSIONS, f"{event_type} missing from EVENT_SCHEMA_VERSIONS"
    assert event_type in EVENT_PAYLOAD_TYPES, f"{event_type} missing from EVENT_PAYLOAD_TYPES"
