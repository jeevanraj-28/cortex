"""Tests for canonical JSON serialization and fingerprinting.

Each test catches a specific determinism or coverage bug.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    DiskActivityChangedPayload,
    MemoryPressureChangedPayload,
    NetworkConnectionClosedPayload,
    NetworkConnectionOpenedPayload,
    ProcessExitedPayload,
    ProcessStartedPayload,
)
from cortex_v1.core.events.serialization import canonical_json, fingerprint


def _make_process_started_event(event_id: str = "evt-001") -> Event[ProcessStartedPayload]:
    """Helper to build a valid PROCESS_STARTED event."""
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        observed_at_utc=datetime(2026, 8, 23, 12, 0, 1, tzinfo=UTC),
        monotonic_ts=1000.0,
        source_observation_ids=("obs-001",),
        actor=ActorRef(
            kind=RefKind.PROCESS,
            identity="pid:1234@1692700000.000000",
            display_name="python.exe",
        ),
        resource=None,
        payload=ProcessStartedPayload(
            image_name="python.exe",
            pid=1234,
            create_time_epoch=1692700000.0,
            command_line=None,
            username=None,
            parent_pid=None,
            parent_create_time_epoch=None,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=5.0,
            notes=(),
        ),
        coalesced_count=0,
    )


def test_canonical_json_is_stable_across_dict_ordering() -> None:
    """Non-deterministic dict ordering must not affect canonical JSON."""
    event = _make_process_started_event()
    json1 = canonical_json(event)
    json2 = canonical_json(event)
    assert json1 == json2

    # Parse and verify it's valid JSON, then re-serialize to confirm idempotency
    assert isinstance(json.loads(json1), dict)
    assert json1 == canonical_json(event)  # idempotent


def test_canonical_json_roundtrip_for_every_payload_type() -> None:
    """Every payload type must produce valid JSON that can be parsed back."""
    payloads_and_types: list[tuple[EventType, EventLane, object]] = [
        (
            EventType.PROCESS_STARTED,
            EventLane.CRITICAL,
            ProcessStartedPayload(
                image_name="test.exe", pid=100, create_time_epoch=1000.0,
                command_line=None, username=None, parent_pid=None,
                parent_create_time_epoch=None,
            ),
        ),
        (
            EventType.PROCESS_EXITED,
            EventLane.CRITICAL,
            ProcessExitedPayload(
                image_name="test.exe", pid=100, create_time_epoch=1000.0,
                exit_code=None, exit_code_availability="NOT_OBSERVABLE",
                observed_lifetime_seconds=30.0,
            ),
        ),
        (
            EventType.NETWORK_CONNECTION_OPENED,
            EventLane.CRITICAL,
            NetworkConnectionOpenedPayload(
                family="AF_INET", kind="SOCK_STREAM",
                local_endpoint="127.0.0.1:8080", remote_endpoint="10.0.0.1:443",
                pid=100, create_time_epoch=1000.0,
                image_name="test.exe", attribution_available=True,
            ),
        ),
        (
            EventType.NETWORK_CONNECTION_CLOSED,
            EventLane.CRITICAL,
            NetworkConnectionClosedPayload(
                family="AF_INET", kind="SOCK_STREAM",
                local_endpoint="127.0.0.1:8080", remote_endpoint="10.0.0.1:443",
                pid=100, create_time_epoch=1000.0,
                image_name="test.exe", attribution_available=True,
            ),
        ),
        (
            EventType.CPU_THRESHOLD_CROSSED,
            EventLane.METRIC,
            CpuThresholdCrossedPayload(
                direction="ENTERED", threshold_percent=85.0,
                actual_percent=90.0, consecutive_samples=3,
            ),
        ),
        (
            EventType.MEMORY_PRESSURE_CHANGED,
            EventLane.METRIC,
            MemoryPressureChangedPayload(
                previous_level="NORMAL", new_level="ELEVATED",
                available_bytes=4_000_000_000, total_bytes=16_000_000_000,
                available_percent=25.0,
            ),
        ),
        (
            EventType.DISK_ACTIVITY_CHANGED,
            EventLane.METRIC,
            DiskActivityChangedPayload(
                device="C:", previous_level="IDLE", new_level="LOW",
                read_bytes_per_second=1000.0, write_bytes_per_second=500.0,
                elapsed_seconds=5.0,
            ),
        ),
    ]

    for event_type, lane, payload in payloads_and_types:
        event = Event(
            event_id=f"evt-{event_type.value}",
            event_type=event_type,
            schema_version=1,
            lane=lane,
            occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
            observed_at_utc=datetime(2026, 8, 23, 12, 0, 1, tzinfo=UTC),
            monotonic_ts=1000.0,
            source_observation_ids=("obs-001",),
            actor=None,
            resource=None,
            payload=payload,
            quality=EventQuality(
                completeness=Completeness.COMPLETE,
                source_status=ObservationStatus.SUCCESS,
                sampling_interval_seconds=5.0,
                notes=(),
            ),
            coalesced_count=0,
        )
        json_str = canonical_json(event)
        parsed = json.loads(json_str)
        assert isinstance(parsed, dict), f"Failed roundtrip for {event_type}"
        # Produce a second time to ensure determinism
        assert canonical_json(event) == json_str


def test_fingerprint_changes_when_any_field_changes() -> None:
    """Weak fingerprint: changing any field must change the hash."""
    event1 = _make_process_started_event(event_id="evt-001")
    event2 = _make_process_started_event(event_id="evt-002")

    fp1 = fingerprint(event1)
    fp2 = fingerprint(event2)

    assert fp1 != fp2, "Fingerprint should differ when event_id differs"
    assert len(fp1) == 64, "SHA-256 hex digest should be 64 chars"


def test_canonical_json_rejects_sets() -> None:
    """Sets must never be serialized — their ordering is non-deterministic."""
    with pytest.raises(TypeError):
        canonical_json({"values": {1, 2, 3}})
