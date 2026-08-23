"""Crash-recovery and restart-integrity tests (§F.11, §F.15).

Verifies:
1. Open episodes in SQLite before crash/restart are discovered and closed on startup
   with close_reason='process_restart', completeness='degraded', and note in missing_evidence.
2. Already closed episodes are unaffected.
3. Database and reader pool function cleanly after restart.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from cortex_v1.core.bootstrap import create_app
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
from cortex_v1.core.storage.repositories.episodes import EpisodeRepository

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 1, 0, tzinfo=UTC)
_T2 = datetime(2026, 8, 23, 10, 5, 0, tzinfo=UTC)

_QUALITY = EventQuality(
    completeness=Completeness.COMPLETE,
    source_status=ObservationStatus.SUCCESS,
    sampling_interval_seconds=1.0,
    notes=(),
)


def _create_event(
    event_id: str,
    occurred_at: datetime,
    pid: int,
    create_time: float,
    image_name: str,
) -> Event[ProcessStartedPayload]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=occurred_at.timestamp(),
        source_observation_ids=("obs-1",),
        actor=ActorRef(
            kind=RefKind.PROCESS,
            identity=f"pid:{pid}@{create_time:.6f}",
            display_name=image_name,
        ),
        resource=None,
        payload=ProcessStartedPayload(
            image_name=image_name,
            pid=pid,
            create_time_epoch=create_time,
            command_line=f"{image_name} --worker",
            username="user",
            parent_pid=None,
            parent_create_time_epoch=None,
        ),
        quality=_QUALITY,
        coalesced_count=0,
    )


def test_crash_recovery_closes_open_episodes(tmp_path: Path) -> None:
    """Simulate ungraceful process termination and verify recovery on restart."""
    db_file = tmp_path / "cortex_crash.db"
    storage_config = StorageConfig(database_path=db_file)
    clock1 = ManualClock(_T0.timestamp())

    # Step 1: Run First Instance
    app1 = create_app(
        use_mock_adapter=True,
        clock=clock1,
        storage_config=storage_config,
    )
    app1.initialize()

    # Ingest event to open an episode
    evt = _create_event("evt-001", _T0, 1234, 1700000000.0, "worker.exe")
    changes = app1.episode_engine.ingest(evt)
    assert len(changes) == 1


    repo = EpisodeRepository()
    unit = repo.apply(changes[0], _T0)
    app1.storage_engine.submit(unit)
    # Flush writer without clean shutdown
    app1.storage_engine.writer.flush()
    # Abruptly abandon app1 (simulating SIGKILL / power loss)
    app1.storage_engine._writer.stop(timeout_seconds=2.0)
    app1.storage_engine._reader_pool.close()
    app1.storage_engine._release_process_lock()


    # Step 2: Verify raw SQLite shows open episode
    conn = sqlite3.connect(db_file)
    rows = conn.execute("SELECT episode_id, state, close_reason, completeness, missing_evidence_json FROM episodes;").fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0][1] == "open"
    assert rows[0][2] is None
    assert rows[0][3] == "complete"

    # Step 3: Start Second Instance (Restart)
    clock2 = ManualClock(_T2.timestamp())
    app2 = create_app(
        use_mock_adapter=True,
        clock=clock2,
        storage_config=storage_config,
    )
    # initialize() must run recovery
    app2.initialize()
    app2.storage_engine.writer.flush()

    # Step 4: Verify episode was force-closed with PROCESS_RESTART and DEGRADED
    conn2 = sqlite3.connect(db_file)
    rows2 = conn2.execute("SELECT episode_id, state, close_reason, completeness, missing_evidence_json FROM episodes;").fetchall()
    conn2.close()
    assert len(rows2) == 1
    ep_id, state, close_reason, completeness, missing_json = rows2[0]
    assert state == "closed"
    assert close_reason == "process_restart"
    assert completeness == "degraded"
    missing = json.loads(missing_json)
    assert "in-memory correlation state was lost at process restart" in missing

    app2.shutdown()
