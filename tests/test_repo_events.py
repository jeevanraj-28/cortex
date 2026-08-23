"""Tests for EventRepository write path, atomic observation linkage, and idempotency."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.contracts import ObservationStatus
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
    ProcessStartedPayload,
)
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.events import EventRepository


def _make_sample_event(event_id: str = "evt-123") -> Event[ProcessStartedPayload]:
    now = datetime(2026, 8, 23, 12, 0, 0, 0, tzinfo=UTC)
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-1", "obs-2"),
        actor=ActorRef(kind=RefKind.PROCESS, identity="pid:100@1.0", display_name="proc.exe"),
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="sys:proc", display_name="system"),
        payload=ProcessStartedPayload(
            image_name="proc.exe",
            pid=100,
            create_time_epoch=1.0,
            command_line="proc.exe --run",
            username="user",
            parent_pid=1,
            parent_create_time_epoch=0.5,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )


@pytest.mark.storage
def test_event_insert_is_idempotent_on_duplicate_event_id(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_event_dup.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = EventRepository()
    evt = _make_sample_event("evt-dup")
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    unit1 = repo.append(evt, now)
    engine.submit(unit1)

    # Re-insert same event
    unit2 = repo.append(evt, now)
    engine.submit(unit2)

    engine.stop(timeout_seconds=2.0)

    # Verify only 1 row exists
    conn = sqlite3.connect(db_file)
    count = conn.execute("SELECT COUNT(*) FROM events WHERE event_id='evt-dup';").fetchone()[0]
    assert count == 1
    conn.close()


@pytest.mark.storage
def test_event_and_its_observation_links_are_written_in_one_transaction(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_event_links.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = EventRepository()
    evt = _make_sample_event("evt-linked")
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    unit = repo.append(evt, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    evt_row = conn.execute("SELECT event_id, payload_json FROM events WHERE event_id='evt-linked';").fetchone()
    assert evt_row is not None
    assert evt_row[1] == canonical_json(evt.payload)

    link_rows = conn.execute(
        "SELECT observation_id, position FROM event_observation_links WHERE event_id='evt-linked' ORDER BY position ASC;"
    ).fetchall()
    assert len(link_rows) == 2
    assert link_rows[0] == ("obs-1", 0)
    assert link_rows[1] == ("obs-2", 1)
    conn.close()


@pytest.mark.storage
def test_persisted_payload_json_equals_canonical_json_of_the_payload(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_canonical_payload.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = EventRepository()
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    payload = CpuThresholdCrossedPayload(
        direction="above",
        threshold_percent=80.0,
        actual_percent=88.5,
        consecutive_samples=3,
    )
    evt = Event(
        event_id="evt-cpu-1",
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-cpu-1",),
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=payload,
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )

    unit = repo.append(evt, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    persisted_json = conn.execute("SELECT payload_json FROM events WHERE event_id='evt-cpu-1';").fetchone()[0]
    assert persisted_json == canonical_json(payload)
    conn.close()


@pytest.mark.storage
def test_persisted_row_roundtrips_to_an_equal_domain_object(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_roundtrip.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = EventRepository()
    evt = _make_sample_event("evt-roundtrip")
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    unit = repo.append(evt, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT event_id, event_type, schema_version, lane, occurred_at_utc, observed_at_utc, "
        "monotonic_ts, actor_kind, actor_identity, actor_display_name, resource_kind, "
        "resource_identity, resource_display_name, completeness, source_status, "
        "sampling_interval_seconds, coalesced_count FROM events WHERE event_id='evt-roundtrip';"
    ).fetchone()
    assert row is not None
    assert row[0] == evt.event_id
    assert row[1] == evt.event_type.value
    assert row[2] == evt.schema_version
    assert row[3] == evt.lane.value
    assert row[6] == evt.monotonic_ts
    assert row[7] == (evt.actor.kind.value if evt.actor else None)
    assert row[8] == (evt.actor.identity if evt.actor else None)
    assert row[9] == (evt.actor.display_name if evt.actor else None)
    assert row[10] == (evt.resource.kind.value if evt.resource else None)
    assert row[11] == (evt.resource.identity if evt.resource else None)
    assert row[12] == (evt.resource.display_name if evt.resource else None)
    assert row[13] == evt.quality.completeness.value
    assert row[14] == evt.quality.source_status.value
    assert row[15] == evt.quality.sampling_interval_seconds
    assert row[16] == evt.coalesced_count
    conn.close()

