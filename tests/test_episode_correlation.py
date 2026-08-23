"""Tests verifying deterministic, identity-derived correlation keys across all EventTypes."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.episodes.contracts import CorrelationKind
from cortex_v1.core.episodes.correlation import derive_correlation_key
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
    ResourceRef,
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


def _make_event(
    event_type: EventType,
    lane: EventLane,
    actor: ActorRef | None,
    resource: ResourceRef | None,
    payload: object,
) -> Event:
    now = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
    return Event(
        event_id=f"evt-{event_type.value}",
        event_type=event_type,
        schema_version=1,
        lane=lane,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=100.0,
        source_observation_ids=("obs-1",),
        actor=actor,
        resource=resource,
        payload=payload,
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )


ALL_EVENT_TEST_CASES = [
    (
        EventType.PROCESS_STARTED,
        EventLane.CRITICAL,
        ActorRef(kind=RefKind.PROCESS, identity="pid:1234@1700000000.000000", display_name="app.exe"),
        None,
        ProcessStartedPayload("app.exe", 1234, 1700000000.0, "app.exe", "user", 100, 1699999999.0),
        CorrelationKind.ACTOR,
        "pid:1234@1700000000.000000",
    ),
    (
        EventType.PROCESS_EXITED,
        EventLane.CRITICAL,
        ActorRef(kind=RefKind.PROCESS, identity="pid:1234@1700000000.000000", display_name="app.exe"),
        None,
        ProcessExitedPayload("app.exe", 1234, 1700000000.0, 0, "OBSERVED", 60.0),
        CorrelationKind.ACTOR,
        "pid:1234@1700000000.000000",
    ),
    (
        EventType.NETWORK_CONNECTION_OPENED,
        EventLane.CRITICAL,
        ActorRef(kind=RefKind.PROCESS, identity="pid:5678@1700000000.000000", display_name="curl.exe"),
        ResourceRef(kind=RefKind.ENDPOINT, identity="endpoint:1.2.3.4:443", display_name="1.2.3.4:443"),
        NetworkConnectionOpenedPayload("AF_INET", "SOCK_STREAM", "127.0.0.1:50000", "1.2.3.4:443", 5678, 1700000000.0, "curl.exe", True),
        CorrelationKind.ACTOR,
        "pid:5678@1700000000.000000",
    ),
    (
        EventType.NETWORK_CONNECTION_CLOSED,
        EventLane.CRITICAL,
        ActorRef(kind=RefKind.PROCESS, identity="pid:5678@1700000000.000000", display_name="curl.exe"),
        ResourceRef(kind=RefKind.ENDPOINT, identity="endpoint:1.2.3.4:443", display_name="1.2.3.4:443"),
        NetworkConnectionClosedPayload("AF_INET", "SOCK_STREAM", "127.0.0.1:50000", "1.2.3.4:443", 5678, 1700000000.0, "curl.exe", True),
        CorrelationKind.ACTOR,
        "pid:5678@1700000000.000000",
    ),
    (
        EventType.CPU_THRESHOLD_CROSSED,
        EventLane.METRIC,
        None,
        ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        CpuThresholdCrossedPayload("above", 80.0, 85.0, 1),
        CorrelationKind.SYSTEM,
        "cpu",
    ),
    (
        EventType.MEMORY_PRESSURE_CHANGED,
        EventLane.METRIC,
        None,
        ResourceRef(kind=RefKind.SYSTEM, identity="system:memory", display_name="Memory"),
        MemoryPressureChangedPayload("NORMAL", "ELEVATED", 1000000000, 8000000000, 12.5),
        CorrelationKind.SYSTEM,
        "memory",
    ),
    (
        EventType.DISK_ACTIVITY_CHANGED,
        EventLane.METRIC,
        None,
        ResourceRef(kind=RefKind.VOLUME, identity="volume:C:", display_name="C:"),
        DiskActivityChangedPayload("C:", "IDLE", "MODERATE", 50.0, 10.0, 2.0),
        CorrelationKind.RESOURCE,
        "volume:C:",
    ),
]


@pytest.mark.parametrize("event_type,lane,actor,resource,payload,expected_kind,expected_identity", ALL_EVENT_TEST_CASES)
def test_correlation_key_is_identity_derived_for_every_event_type(
    event_type: EventType,
    lane: EventLane,
    actor: ActorRef | None,
    resource: ResourceRef | None,
    payload: object,
    expected_kind: CorrelationKind,
    expected_identity: str,
) -> None:
    event = _make_event(event_type, lane, actor, resource, payload)
    key = derive_correlation_key(event)

    assert key.kind == expected_kind
    assert key.identity == expected_identity
    assert key.as_text() == f"{expected_kind.value}:{expected_identity}"


def test_network_event_without_attribution_uses_resource_key_not_actor_key() -> None:
    event = _make_event(
        event_type=EventType.NETWORK_CONNECTION_OPENED,
        lane=EventLane.CRITICAL,
        actor=None,  # No attribution available
        resource=ResourceRef(kind=RefKind.NIC, identity="nic:Wi-Fi", display_name="Wi-Fi"),
        payload=NetworkConnectionOpenedPayload("AF_INET", "SOCK_STREAM", "127.0.0.1:50000", "1.2.3.4:443", None, None, None, False),
    )
    key = derive_correlation_key(event)
    assert key.kind == CorrelationKind.RESOURCE
    assert key.identity == "nic:Wi-Fi"
    assert key.as_text() == "resource:nic:Wi-Fi"


def test_correlation_key_is_stable_across_two_identical_events() -> None:
    event1 = _make_event(
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        lane=EventLane.METRIC,
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload("above", 80.0, 85.0, 1),
    )
    event2 = _make_event(
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        lane=EventLane.METRIC,
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload("above", 80.0, 90.0, 2),
    )
    assert derive_correlation_key(event1) == derive_correlation_key(event2)


def test_process_correlation_key_includes_create_time_not_bare_pid() -> None:
    actor = ActorRef(kind=RefKind.PROCESS, identity="pid:42@1700000000.123456", display_name="worker.exe")
    event = _make_event(
        event_type=EventType.PROCESS_STARTED,
        lane=EventLane.CRITICAL,
        actor=actor,
        resource=None,
        payload=ProcessStartedPayload("worker.exe", 42, 1700000000.123456, "worker.exe", "user", 1, 1700000000.0),
    )
    key = derive_correlation_key(event)
    assert key.identity == "pid:42@1700000000.123456"
    assert "1700000000.123456" in key.identity
