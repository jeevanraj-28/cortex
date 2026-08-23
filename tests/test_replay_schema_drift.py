"""Tests for P3.9 — Schema version drift handling during replay (§F.13).

Verifies:
- Any stored event with schema_version != current raises SchemaDriftError unless allow_schema_drift=True
- When allow_schema_drift=True, every drift is reported in drift_notes
"""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime, timedelta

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
)
from cortex_v1.core.events.payloads import ProcessStartedPayload
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.events import EventRepository
from cortex_v1.core.timeline.replay import StoredEvidenceReplayEngine
from cortex_v1.core.timeline.replay_contracts import (
    ReplayRequest,
    SchemaDriftError,
)

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 10, 0, tzinfo=UTC)

_QUALITY = EventQuality(
    completeness=Completeness.COMPLETE,
    source_status=ObservationStatus.SUCCESS,
    sampling_interval_seconds=1.0,
    notes=(),
)

_ACTOR = ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="app.exe")


def _make_event(event_id: str, t: datetime, schema_version: int = 1) -> Event[ProcessStartedPayload]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=schema_version,
        lane=EventLane.CRITICAL,
        occurred_at_utc=t,
        observed_at_utc=t,
        monotonic_ts=t.timestamp(),
        source_observation_ids=("obs-1",),
        actor=_ACTOR,
        resource=None,
        payload=ProcessStartedPayload("app.exe", 100, 1700000000.0, "app.exe", "user", None, None),
        quality=_QUALITY,
        coalesced_count=1,
    )


def _seed_db_with_drift(tmp_path: pathlib.Path) -> pathlib.Path:
    db_file = tmp_path / "drift_test.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    ev_repo = EventRepository()
    # Event 1: current version 1
    engine.submit(ev_repo.append(_make_event("evt-current", _T0, schema_version=1), _T0))
    engine.stop(timeout_seconds=2.0)

    # Directly insert an older event with schema_version = 0 / 2
    conn = sqlite3.connect(db_file)
    conn.execute(
        "INSERT INTO events ("
        "event_id, event_type, schema_version, lane, occurred_at_utc, observed_at_utc, "
        "monotonic_ts, completeness, source_status, quality_notes_json, coalesced_count, "
        "payload_json, payload_fingerprint, ingested_at_utc"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
        (
            "evt-legacy-99",
            "process.started",
            99,  # Legacy version
            "critical",
            (_T0 + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            (_T0 + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            100.0,
            "complete",
            "SUCCESS",
            "[]",
            1,
            '{"image_name": "app.exe", "pid": 100, "create_time_epoch": 1700000000.0, "command_line": "app.exe", "username": "user", "parent_pid": null, "parent_create_time_epoch": null}',
            "fp-dummy",
            _T0.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        ),
    )
    conn.commit()
    conn.close()
    return db_file


@pytest.mark.storage
def test_schema_version_drift_raises_unless_explicitly_allowed(tmp_path: pathlib.Path) -> None:
    """Silent coercion of old rows: schema drift raises SchemaDriftError by default."""
    db_file = _seed_db_with_drift(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T1,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=False,
    )

    with pytest.raises(SchemaDriftError) as exc_info:
        engine.replay(req)

    assert "schema_version" in str(exc_info.value).lower()
    assert "99" in str(exc_info.value)


@pytest.mark.storage
def test_allowed_schema_drift_is_reported_in_the_result(tmp_path: pathlib.Path) -> None:
    """Invisible drift: when allow_schema_drift=True, drift notes capture every legacy row."""
    db_file = _seed_db_with_drift(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T1,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=True,
    )

    res = engine.replay(req)
    assert 99 in res.schema_versions_seen
    assert len(res.drift_notes) > 0
    assert any("evt-legacy-99" in note for note in res.drift_notes)
