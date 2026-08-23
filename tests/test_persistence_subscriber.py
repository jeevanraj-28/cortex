"""Tests for PersistenceSubscriber event and detection handling."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.events.envelope import (
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
    ResourceRef,
)
from cortex_v1.core.events.payloads import CpuThresholdCrossedPayload
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.persistence_subscriber import PersistenceSubscriber


@pytest.mark.storage
def test_persistence_subscriber_persists_events_and_detections(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_subscriber.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    sub = PersistenceSubscriber(engine, clock=clock)
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    evt = Event(
        event_id="evt-sub-1",
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-sub-1",),
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload(
            direction="above",
            threshold_percent=80.0,
            actual_percent=85.0,
            consecutive_samples=2,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )

    det = Detection(
        detection_id="det-sub-1",
        rule_id="spike.v1",
        rule_version="1.0.0",
        scope_key="system:cpu",
        detected_at_utc=now,
        window_start_utc=now,
        window_end_utc=now,
        severity=Severity.MEDIUM,
        confidence=Confidence.HIGH,
        summary="CPU spike observed",
        evidence=(EvidenceRef(kind=EvidenceKind.EVENT, identifier="evt-sub-1"),),
        evidence_truncated=False,
        limitations=("sampling gap",),
        recurrence_count=1,
        first_seen_utc=now,
        last_seen_utc=now,
    )

    sub.handle_event(evt)
    sub.handle_detection(det)

    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    evt_count = conn.execute("SELECT COUNT(*) FROM events WHERE event_id='evt-sub-1';").fetchone()[0]
    det_count = conn.execute("SELECT COUNT(*) FROM detections WHERE detection_id='det-sub-1';").fetchone()[0]
    assert evt_count == 1
    assert det_count == 1
    conn.close()

    stats = sub.stats()
    assert stats["events_submitted"] == 1
    assert stats["detections_submitted"] == 1


@pytest.mark.storage
def test_persistence_subscriber_never_blocks_the_bus(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_non_blocking.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    sub = PersistenceSubscriber(engine, clock=clock)
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    evt = Event(
        event_id="evt-perf-1",
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-1",),
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload(
            direction="above",
            threshold_percent=80.0,
            actual_percent=85.0,
            consecutive_samples=2,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )

    # Submitting should be immediate and non-blocking
    sub.handle_event(evt)
    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_persistence_subscriber_reports_events_not_persisted_when_writer_rejects(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_rejected.db"
    # Set queue max units to 1 so queue fills up quickly
    config = StorageConfig(database_path=db_file, writer_queue_maxsize=1)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    sub = PersistenceSubscriber(engine, clock=clock)
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    evt = Event(
        event_id="evt-rej-1",
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-1",),
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload(
            direction="above",
            threshold_percent=80.0,
            actual_percent=85.0,
            consecutive_samples=2,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )

    engine.stop(timeout_seconds=2.0)
    # Submitting to stopped engine rejects write
    sub.handle_event(evt)

    stats = sub.stats()
    assert stats["events_not_persisted"] == 1


@pytest.mark.storage
def test_persistence_subscriber_survives_degraded_storage_and_recovers(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_sub_degraded.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    sub = PersistenceSubscriber(engine, clock=clock)
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # Force degraded mode on engine
    engine._state = engine._state.DEGRADED

    evt = Event(
        event_id="evt-spill-1",
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=1000.0,
        source_observation_ids=("obs-1",),
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload(
            direction="above",
            threshold_percent=80.0,
            actual_percent=85.0,
            consecutive_samples=2,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )

    sub.handle_event(evt)
    stats = sub.stats()
    assert stats["events_spilled"] == 1

    # Recover
    engine.recover()
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    count = conn.execute("SELECT COUNT(*) FROM events WHERE event_id='evt-spill-1';").fetchone()[0]
    assert count == 1
    conn.close()

