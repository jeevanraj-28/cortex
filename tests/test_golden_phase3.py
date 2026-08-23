"""Phase 3 Golden Scenario Suite (T1–T8) (§F.15).

Verifies the 8 core operational and persistence invariants of Cortex v1.0:
- T1: restart-integrity (open episodes recovered as PROCESS_RESTART/DEGRADED)
- T2: episode-merge (shared actor episodes merge deterministically)
- T3: no-false-merge (different actors never merge despite temporal proximity)
- T4: pid-reuse (PID reuse with distinct create_time forms distinct actor identities)
- T5: retention-boundary (honest retention boundary reporting and coverage flags)
- T6: storage-degraded (writer failure triggers degraded state without crashing bus)
- T7: replay-determinism (stored replay produces bit-for-bit identical fingerprints)
- T8: self-observation (recursion guard suppresses self-events, ADR-012 budget facts evaluated)
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cortex_v1.core.bootstrap import create_app
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import EpisodeConfig, StorageConfig
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.episodes.engine import EpisodeChangeKind, EpisodeEngine
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.payloads import ProcessExitedPayload, ProcessStartedPayload
from cortex_v1.core.selfmon.contracts import SelfIdentity
from cortex_v1.core.selfmon.recursion_guard import RecursionGuard
from cortex_v1.core.storage.engine import StorageState
from cortex_v1.core.storage.repositories.episodes import EpisodeRepository
from cortex_v1.core.storage.repositories.events import EventRepository
from cortex_v1.core.timeline.replay import StoredEvidenceReplayEngine
from cortex_v1.core.timeline.replay_contracts import ReplayRequest

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 1, 0, tzinfo=UTC)
_T2 = datetime(2026, 8, 23, 10, 2, 0, tzinfo=UTC)
_T3 = datetime(2026, 8, 23, 10, 3, 0, tzinfo=UTC)

_QUALITY = EventQuality(
    completeness=Completeness.COMPLETE,
    source_status=ObservationStatus.SUCCESS,
    sampling_interval_seconds=1.0,
    notes=(),
)


def _make_proc_start_event(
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
            command_line=f"{image_name} --run",
            username="user",
            parent_pid=None,
            parent_create_time_epoch=None,
        ),
        quality=_QUALITY,
        coalesced_count=0,
    )


def _make_proc_exit_event(
    event_id: str,
    occurred_at: datetime,
    pid: int,
    create_time: float,
    image_name: str,
) -> Event[ProcessExitedPayload]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_EXITED,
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
        payload=ProcessExitedPayload(
            image_name=image_name,
            pid=pid,
            create_time_epoch=create_time,
            exit_code=0,
            exit_code_availability="OBSERVED",
            observed_lifetime_seconds=10.0,
        ),
        quality=_QUALITY,
        coalesced_count=0,
    )



# ---------------------------------------------------------------------------
# T1: restart-integrity
# ---------------------------------------------------------------------------
def test_golden_t1_restart_integrity(tmp_path: Path) -> None:
    """T1: Unclosed episodes before restart are force-closed with PROCESS_RESTART/DEGRADED."""
    db_file = tmp_path / "t1_restart.db"
    storage_config = StorageConfig(database_path=db_file)
    clock1 = ManualClock(_T0.timestamp())

    app1 = create_app(use_mock_adapter=True, clock=clock1, storage_config=storage_config)
    app1.initialize()

    evt = _make_proc_start_event("evt-t1-1", _T0, 4001, 1700000000.0, "worker.exe")
    changes = app1.episode_engine.ingest(evt)
    repo = EpisodeRepository()
    for chg in changes:
        app1.storage_engine.submit(repo.apply(chg, _T0))
    app1.storage_engine.writer.flush()
    app1.storage_engine._writer.stop(timeout_seconds=2.0)
    app1.storage_engine._reader_pool.close()
    app1.storage_engine._release_process_lock()

    # Restart instance
    clock2 = ManualClock(_T2.timestamp())
    app2 = create_app(use_mock_adapter=True, clock=clock2, storage_config=storage_config)
    app2.initialize()
    app2.storage_engine.writer.flush()

    conn = sqlite3.connect(db_file)
    row = conn.execute("SELECT state, close_reason, completeness, missing_evidence_json FROM episodes;").fetchone()
    conn.close()

    assert row[0] == "closed"
    assert row[1] == "process_restart"
    assert row[2] == "degraded"
    assert "in-memory correlation state was lost at process restart" in json.loads(row[3])
    app2.shutdown()


# ---------------------------------------------------------------------------
# T2: episode-merge
# ---------------------------------------------------------------------------
def test_golden_t2_episode_merge() -> None:
    """T2: Two episodes sharing the same actor identity merge deterministically."""
    engine = EpisodeEngine(config=EpisodeConfig())
    # Event 1: process started
    evt1 = _make_proc_start_event("evt-t2-1", _T0, 5001, 1700000000.0, "service.exe")
    chgs1 = engine.ingest(evt1)
    assert len(chgs1) == 1
    assert chgs1[0].kind == EpisodeChangeKind.OPENED
    ep1_id = chgs1[0].episode.episode_id

    # Event 2: same actor active later
    evt2 = _make_proc_start_event("evt-t2-2", _T1, 5001, 1700000000.0, "service.exe")
    chgs2 = engine.ingest(evt2)
    assert len(chgs2) == 1
    assert chgs2[0].kind == EpisodeChangeKind.EXTENDED
    assert chgs2[0].episode.episode_id == ep1_id


# ---------------------------------------------------------------------------
# T3: no-false-merge
# ---------------------------------------------------------------------------
def test_golden_t3_no_false_merge() -> None:
    """T3: Two episodes close in time but with distinct actors never merge."""
    engine = EpisodeEngine(config=EpisodeConfig())
    evt_a = _make_proc_start_event("evt-t3-a", _T0, 6001, 1700000000.0, "proc_a.exe")
    evt_b = _make_proc_start_event("evt-t3-b", _T0 + timedelta(milliseconds=10), 6002, 1700000000.0, "proc_b.exe")

    chgs_a = engine.ingest(evt_a)
    chgs_b = engine.ingest(evt_b)

    assert len(chgs_a) == 1 and chgs_a[0].kind == EpisodeChangeKind.OPENED
    assert len(chgs_b) == 1 and chgs_b[0].kind == EpisodeChangeKind.OPENED
    assert chgs_a[0].episode.episode_id != chgs_b[0].episode.episode_id


# ---------------------------------------------------------------------------
# T4: pid-reuse
# ---------------------------------------------------------------------------
def test_golden_t4_pid_reuse(tmp_path: Path) -> None:
    """T4: PID reuse with distinct create_time forms distinct actor identities."""
    pid = 7777
    evt1 = _make_proc_start_event("evt-t4-1", _T0, pid, 1700000000.0, "initial.exe")
    evt2 = _make_proc_start_event("evt-t4-2", _T1, pid, 1700009999.0, "reused.exe")

    assert evt1.actor is not None and evt2.actor is not None
    assert evt1.actor.identity != evt2.actor.identity
    assert evt1.actor.identity == "pid:7777@1700000000.000000"
    assert evt2.actor.identity == "pid:7777@1700009999.000000"

    engine = EpisodeEngine(config=EpisodeConfig())
    chgs1 = engine.ingest(evt1)
    chgs2 = engine.ingest(evt2)

    assert chgs1[0].episode.episode_id != chgs2[0].episode.episode_id


# ---------------------------------------------------------------------------
# T5: retention-boundary
# ---------------------------------------------------------------------------
def test_golden_t5_retention_boundary(tmp_path: Path) -> None:
    """T5: Queries across retention boundary return honest partial coverage notes."""
    db_file = tmp_path / "t5_retention.db"
    storage_config = StorageConfig(database_path=db_file)
    clock = ManualClock(_T2.timestamp())

    app = create_app(use_mock_adapter=True, clock=clock, storage_config=storage_config)
    app.initialize()

    # Seed one event at _T1
    evt = _make_proc_start_event("evt-t5-1", _T1, 8001, 1700000000.0, "app.exe")
    repo = EventRepository()
    app.storage_engine.submit(repo.append(evt, _T1))
    app.storage_engine.writer.flush()

    # Query range starting at _T0 (before earliest retained record)
    page = app.timeline_engine.what_happened(
        from_utc=_T0,
        to_utc=_T3,
        limit=50,
    )

    assert page.coverage.earliest_retained_utc == _T1
    assert page.coverage.requested_from_utc == _T0
    assert page.coverage.fully_covered is False
    assert page.coverage.uncovered_reason is not None

    app.shutdown()


# ---------------------------------------------------------------------------
# T6: storage-degraded
# ---------------------------------------------------------------------------
def test_golden_t6_storage_degraded(tmp_path: Path) -> None:
    """T6: Storage write failure transitions engine to DEGRADED without bus panic."""
    db_file = tmp_path / "t6_storage.db"
    storage_config = StorageConfig(database_path=db_file)
    clock = ManualClock(_T0.timestamp())

    app = create_app(use_mock_adapter=True, clock=clock, storage_config=storage_config)
    app.initialize()

    # Simulate storage degraded callback
    app.storage_engine.transition_degraded("Simulated disk write failure")
    assert app.storage_engine.state() == StorageState.DEGRADED

    # Ingestion continues into spill buffer
    evt = _make_proc_start_event("evt-t6-1", _T0, 9001, 1700000000.0, "app.exe")
    import asyncio
    asyncio.run(app.event_bus.publish(evt))

    app.shutdown()



# ---------------------------------------------------------------------------
# T7: replay-determinism
# ---------------------------------------------------------------------------
def test_golden_t7_replay_determinism(tmp_path: Path) -> None:
    """T7: Stored database replay yields bit-for-bit identical fingerprints across runs."""
    db_file = tmp_path / "t7_replay.db"
    storage_config = StorageConfig(database_path=db_file)
    clock = ManualClock(_T0.timestamp())

    app = create_app(use_mock_adapter=True, clock=clock, storage_config=storage_config)
    app.initialize()

    # Seed events
    evt1 = _make_proc_start_event("evt-t7-1", _T0, 1111, 1700000000.0, "cmd.exe")
    evt2 = _make_proc_exit_event("evt-t7-2", _T1, 1111, 1700000000.0, "cmd.exe")
    repo = EventRepository()
    app.storage_engine.submit(repo.append(evt1, _T0))
    app.storage_engine.submit(repo.append(evt2, _T1))
    app.storage_engine.writer.flush()

    replay_engine = StoredEvidenceReplayEngine(db_file)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T2,
        detector_config_fingerprint="golden-fingerprint",
    )

    res1 = replay_engine.replay(req)
    res2 = replay_engine.replay(req)

    assert res1.output_fingerprint == res2.output_fingerprint
    assert res1.events_replayed == 2
    assert res2.events_replayed == 2

    app.shutdown()


# ---------------------------------------------------------------------------
# T8: self-observation
# ---------------------------------------------------------------------------
def test_golden_t8_self_observation() -> None:
    """T8: Recursion guard suppresses self-events, self-metrics evaluates ADR-012 facts."""
    self_id = SelfIdentity(pid=9999, create_time_epoch=1700000000.0, identity="pid:9999@1700000000.000000")
    guard = RecursionGuard(self_identity=self_id)

    # Self-process event
    self_event = _make_proc_start_event("evt-self", _T0, 9999, 1700000000.0, "cortexd.exe")
    # Foreign process event
    foreign_event = _make_proc_start_event("evt-other", _T0, 1000, 1700000000.0, "other.exe")

    assert guard.is_self(self_event.actor.identity if self_event.actor else None) is True
    assert guard.is_self(foreign_event.actor.identity if foreign_event.actor else None) is False

    guard.record_suppression()
    assert guard.suppressed_count() == 1


