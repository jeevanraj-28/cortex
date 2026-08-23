"""Tests for P3.7 — episode restart recovery (F.11.6).

Recovery is a pure write path: read all OPEN episodes from the DB, emit WriteUnits
that close each one with PROCESS_RESTART and DEGRADED completeness.
"""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.detection.contracts import Confidence
from cortex_v1.core.episodes.contracts import (
    CorrelationKey,
    CorrelationKind,
    Episode,
    EpisodeCloseReason,
    EpisodeState,
)
from cortex_v1.core.episodes.engine import EpisodeChange, EpisodeChangeKind
from cortex_v1.core.episodes.recovery import close_orphaned_open_episodes
from cortex_v1.core.events.envelope import ActorRef, Completeness, RefKind
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.episodes import EpisodeRepository

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 11, 0, 0, tzinfo=UTC)

_ACTOR = ActorRef(kind=RefKind.PROCESS, identity="pid:42@1700000000.000000", display_name="app.exe")
_CORR_KEY = CorrelationKey(kind=CorrelationKind.ACTOR, identity="pid:42@1700000000.000000")


def _ep(eid: str, state: EpisodeState = EpisodeState.OPEN, completeness: Completeness = Completeness.COMPLETE) -> Episode:
    closed_at = _T0 if state != EpisodeState.OPEN else None
    close_reason = EpisodeCloseReason.QUIESCENCE if state != EpisodeState.OPEN else None
    return Episode(
        episode_id=eid,
        episode_version=1,
        correlation_key=_CORR_KEY,
        state=state,
        opened_at_utc=_T0,
        last_activity_at_utc=_T0,
        closed_at_utc=closed_at,
        close_reason=close_reason,
        merged_into_episode_id=None,
        continues_from_episode_id=None,
        primary_actor=_ACTOR,
        actors=(_ACTOR,),
        event_ids=(),
        event_ids_truncated=False,
        event_count=0,
        detection_ids=(),
        detection_count=0,
        completeness=completeness,
        confidence=Confidence.LOW,
        summary="app.exe: 0 events over 0s",
        observed_effects=(),
        missing_evidence=("activity between observation samples is not recorded",),
        contrary_evidence=(),
    )


def _db_and_engine(tmp_path: pathlib.Path) -> tuple[StorageEngine, pathlib.Path]:
    db_file = tmp_path / "test_recovery.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()
    return engine, db_file


@pytest.mark.storage
def test_close_orphaned_open_episodes_returns_no_units_when_no_open_episodes_exist(
    tmp_path: pathlib.Path,
) -> None:
    """Baseline: nothing to recover → no write units emitted."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()

    # Insert only a closed episode
    engine.submit(repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=_ep("ep-already-closed", EpisodeState.CLOSED)), _T0))
    engine.stop(timeout_seconds=2.0)

    engine2, _ = _db_and_engine(tmp_path)
    repo2 = EpisodeRepository()
    units = close_orphaned_open_episodes(repo2, db_path=db_file, reason=EpisodeCloseReason.PROCESS_RESTART, now_utc=_T1)
    engine2.stop(timeout_seconds=2.0)
    assert len(units) == 0


@pytest.mark.storage
def test_close_orphaned_open_episodes_closes_every_open_row(tmp_path: pathlib.Path) -> None:
    """All OPEN rows are closed; CLOSED rows remain unchanged."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()

    engine.submit(repo.apply(EpisodeChange(kind=EpisodeChangeKind.OPENED, episode=_ep("ep-o1")), _T0))
    engine.submit(repo.apply(EpisodeChange(kind=EpisodeChangeKind.OPENED, episode=_ep("ep-o2")), _T0))
    engine.submit(repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=_ep("ep-c1", EpisodeState.CLOSED)), _T0))
    engine.stop(timeout_seconds=2.0)

    engine2, _ = _db_and_engine(tmp_path)
    repo2 = EpisodeRepository()
    units = close_orphaned_open_episodes(repo2, db_path=db_file, reason=EpisodeCloseReason.PROCESS_RESTART, now_utc=_T1)
    # Exactly 2 write units — one per open episode
    assert len(units) == 2
    for unit in units:
        engine2.submit(unit)
    engine2.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    open_rows = conn.execute("SELECT COUNT(*) FROM episodes WHERE state='open';").fetchone()[0]
    assert open_rows == 0
    closed_rows = conn.execute("SELECT COUNT(*) FROM episodes WHERE state='closed';").fetchone()[0]
    assert closed_rows == 3  # 2 orphans + 1 pre-existing
    conn.close()


@pytest.mark.storage
def test_close_orphaned_adds_lost_correlation_state_to_missing_evidence(
    tmp_path: pathlib.Path,
) -> None:
    """F.11.6: missing_evidence_json must include the restart reason string."""
    import json

    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()
    engine.submit(repo.apply(EpisodeChange(kind=EpisodeChangeKind.OPENED, episode=_ep("ep-msg")), _T0))
    engine.stop(timeout_seconds=2.0)

    engine2, _ = _db_and_engine(tmp_path)
    repo2 = EpisodeRepository()
    units = close_orphaned_open_episodes(repo2, db_path=db_file, reason=EpisodeCloseReason.PROCESS_RESTART, now_utc=_T1)
    for unit in units:
        engine2.submit(unit)
    engine2.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT completeness, missing_evidence_json, close_reason FROM episodes WHERE episode_id='ep-msg';"
    ).fetchone()
    conn.close()

    assert row[0] == Completeness.DEGRADED.value
    missing = json.loads(row[1])
    assert any("in-memory correlation state was lost at process restart" in m for m in missing)
    assert row[2] == EpisodeCloseReason.PROCESS_RESTART.value
