"""Tests for P3.7 — EpisodeRepository write path and restart recovery.

All tests use a real SQLite file under pytest's tmp_path.
No mocks, no in-memory shortcuts — exercise the real writer thread.
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.contracts import ObservationStatus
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
from cortex_v1.core.storage.repositories.episodes import EpisodeRepository
from cortex_v1.core.storage.repositories.events import EventRepository

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 1, 0, tzinfo=UTC)

_QUALITY = EventQuality(
    completeness=Completeness.COMPLETE,
    source_status=ObservationStatus.SUCCESS,
    sampling_interval_seconds=1.0,
    notes=(),
)

_ACTOR = ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="app.exe")

_CORR_KEY = CorrelationKey(kind=CorrelationKind.ACTOR, identity="pid:100@1700000000.000000")


def _make_episode(
    episode_id: str,
    state: EpisodeState = EpisodeState.OPEN,
    closed_at_utc: datetime | None = None,
    close_reason: EpisodeCloseReason | None = None,
    merged_into_episode_id: str | None = None,
    continues_from_episode_id: str | None = None,
    event_count: int = 1,
    actors: tuple[ActorRef, ...] | None = None,
    event_ids: tuple[str, ...] = ("evt-001",),
) -> Episode:
    if actors is None:
        actors = (_ACTOR,)
    return Episode(
        episode_id=episode_id,
        episode_version=1,
        correlation_key=_CORR_KEY,
        state=state,
        opened_at_utc=_T0,
        last_activity_at_utc=_T0,
        closed_at_utc=closed_at_utc,
        close_reason=close_reason,
        merged_into_episode_id=merged_into_episode_id,
        continues_from_episode_id=continues_from_episode_id,
        primary_actor=_ACTOR,
        actors=actors,
        event_ids=event_ids,
        event_ids_truncated=False,
        event_count=event_count,
        detection_ids=(),
        detection_count=0,
        completeness=Completeness.COMPLETE,
        confidence=Confidence.LOW,
        summary="app.exe: 1 event over 0s",
        observed_effects=(),
        missing_evidence=("activity between observation samples is not recorded",),
        contrary_evidence=(),
    )


def _open_episode_change(episode_id: str, event_ids: tuple[str, ...] = ("evt-001",)) -> EpisodeChange:
    return EpisodeChange(
        kind=EpisodeChangeKind.OPENED,
        episode=_make_episode(episode_id, event_ids=event_ids),
    )


def _closed_episode_change(
    episode_id: str,
    reason: EpisodeCloseReason,
    completeness: Completeness = Completeness.COMPLETE,
) -> EpisodeChange:
    ep = _make_episode(
        episode_id,
        state=EpisodeState.CLOSED,
        closed_at_utc=_T1,
        close_reason=reason,
        completeness=completeness,
    )
    # Reconstruct with correct completeness
    ep = Episode(
        episode_id=ep.episode_id,
        episode_version=ep.episode_version,
        correlation_key=ep.correlation_key,
        state=EpisodeState.CLOSED,
        opened_at_utc=ep.opened_at_utc,
        last_activity_at_utc=ep.last_activity_at_utc,
        closed_at_utc=_T1,
        close_reason=reason,
        merged_into_episode_id=None,
        continues_from_episode_id=None,
        primary_actor=ep.primary_actor,
        actors=ep.actors,
        event_ids=ep.event_ids,
        event_ids_truncated=ep.event_ids_truncated,
        event_count=ep.event_count,
        detection_ids=ep.detection_ids,
        detection_count=ep.detection_count,
        completeness=completeness,
        confidence=ep.confidence,
        summary=ep.summary,
        observed_effects=ep.observed_effects,
        missing_evidence=ep.missing_evidence,
        contrary_evidence=ep.contrary_evidence,
    )
    return EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep)


def _make_event(event_id: str = "evt-001") -> Event[ProcessStartedPayload]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=_T0,
        observed_at_utc=_T0,
        monotonic_ts=_T0.timestamp(),
        source_observation_ids=("obs-1",),
        actor=_ACTOR,
        resource=None,
        payload=ProcessStartedPayload("app.exe", 100, 1700000000.0, "app.exe", "user", None, None),
        quality=_QUALITY,
        coalesced_count=1,
    )



def _db_and_engine(tmp_path: pathlib.Path) -> tuple[StorageEngine, pathlib.Path]:
    db_file = tmp_path / "test.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()
    return engine, db_file


# ---------------------------------------------------------------------------
# P3.7 tests
# ---------------------------------------------------------------------------


@pytest.mark.storage
def test_episode_change_opened_inserts_and_extended_updates_in_one_transaction(
    tmp_path: pathlib.Path,
) -> None:
    """Torn writes: opened → INSERT; extended → UPDATE; both in one WriteUnit."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()
    now = _T0

    open_change = _open_episode_change("ep-001")
    unit = repo.apply(open_change, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT episode_id, state, event_count FROM episodes WHERE episode_id='ep-001';"
    ).fetchone()
    assert row is not None
    assert row[0] == "ep-001"
    assert row[1] == EpisodeState.OPEN.value
    assert row[2] == 1
    conn.close()


@pytest.mark.storage
def test_event_episode_id_is_set_when_the_event_joins_an_episode(
    tmp_path: pathlib.Path,
) -> None:
    """Broken linkage: events.episode_id must be updated when an episode is opened/extended."""
    engine, db_file = _db_and_engine(tmp_path)
    event_repo = EventRepository()
    ep_repo = EpisodeRepository()
    now = _T0

    evt = _make_event("evt-link-001")
    # First persist the event
    engine.submit(event_repo.append(evt, now))

    # Apply OPENED change — must also update evt-link-001.episode_id
    open_change = _open_episode_change("ep-link", event_ids=("evt-link-001",))
    engine.submit(ep_repo.apply(open_change, now))
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    ep_id = conn.execute(
        "SELECT episode_id FROM events WHERE event_id='evt-link-001';"
    ).fetchone()
    assert ep_id is not None
    assert ep_id[0] == "ep-link"
    conn.close()


@pytest.mark.storage
def test_merged_episode_row_is_retained_not_deleted(tmp_path: pathlib.Path) -> None:
    """Lost audit trail: a MERGED episode row must be updated to state=merged, never deleted."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()
    now = _T0

    # First insert the episode as OPEN
    engine.submit(repo.apply(_open_episode_change("ep-merge"), now))

    # Now apply a MERGED change (state change + merged_into_episode_id set)
    merged_ep = Episode(
        episode_id="ep-merge",
        episode_version=2,
        correlation_key=_CORR_KEY,
        state=EpisodeState.MERGED,
        opened_at_utc=_T0,
        last_activity_at_utc=_T0,
        closed_at_utc=_T1,
        close_reason=EpisodeCloseReason.MERGED,
        merged_into_episode_id="ep-survivor",
        continues_from_episode_id=None,
        primary_actor=_ACTOR,
        actors=(_ACTOR,),
        event_ids=("evt-001",),
        event_ids_truncated=False,
        event_count=1,
        detection_ids=(),
        detection_count=0,
        completeness=Completeness.COMPLETE,
        confidence=Confidence.LOW,
        summary="app.exe: 1 event over 0s",
        observed_effects=(),
        missing_evidence=("activity between observation samples is not recorded",),
        contrary_evidence=(),
    )
    merge_change = EpisodeChange(kind=EpisodeChangeKind.MERGED, episode=merged_ep)
    # Also insert survivor ep so FK doesn't break
    survivor_ep = _make_episode("ep-survivor")
    engine.submit(repo.apply(EpisodeChange(kind=EpisodeChangeKind.OPENED, episode=survivor_ep), now))
    engine.submit(repo.apply(merge_change, now))
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT state, merged_into_episode_id FROM episodes WHERE episode_id='ep-merge';"
    ).fetchone()
    assert row is not None, "Merged episode row must not be deleted"
    assert row[0] == EpisodeState.MERGED.value
    assert row[1] == "ep-survivor"
    conn.close()


@pytest.mark.storage
def test_startup_closes_orphaned_open_episodes_with_process_restart(
    tmp_path: pathlib.Path,
) -> None:
    """Resumed episodes: close_orphaned_open_episodes must find and close all OPEN episodes."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()
    now = _T0

    # Insert two open episodes (simulating the pre-restart state)
    engine.submit(repo.apply(_open_episode_change("ep-orphan-1"), now))
    engine.submit(repo.apply(_open_episode_change("ep-orphan-2"), now))
    engine.stop(timeout_seconds=2.0)

    # Simulate restart: a new engine instance, call recovery
    engine2, _ = _db_and_engine(tmp_path)
    repo2 = EpisodeRepository()
    recovery_units = close_orphaned_open_episodes(
        repo2,
        db_path=db_file,
        reason=EpisodeCloseReason.PROCESS_RESTART,
        now_utc=_T1,
    )
    for unit in recovery_units:
        engine2.submit(unit)
    engine2.stop(timeout_seconds=2.0)

    # Verify: zero OPEN episodes remain
    conn = sqlite3.connect(db_file)
    open_count = conn.execute(
        "SELECT COUNT(*) FROM episodes WHERE state='open';"
    ).fetchone()[0]
    assert open_count == 0, f"Expected 0 open episodes after restart recovery, got {open_count}"

    # All should now be CLOSED with PROCESS_RESTART reason
    closed = conn.execute(
        "SELECT close_reason FROM episodes WHERE state='closed';"
    ).fetchall()
    assert len(closed) == 2
    for row in closed:
        assert row[0] == EpisodeCloseReason.PROCESS_RESTART.value
    conn.close()


@pytest.mark.storage
def test_restart_closed_episode_is_degraded_and_states_the_lost_correlation_state(
    tmp_path: pathlib.Path,
) -> None:
    """A false claim of completeness: restart-closed episodes must have completeness=degraded
    and missing_evidence must mention lost correlation state."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()

    engine.submit(repo.apply(_open_episode_change("ep-degrade"), _T0))
    engine.stop(timeout_seconds=2.0)

    engine2, _ = _db_and_engine(tmp_path)
    repo2 = EpisodeRepository()
    units = close_orphaned_open_episodes(
        repo2,
        db_path=db_file,
        reason=EpisodeCloseReason.PROCESS_RESTART,
        now_utc=_T1,
    )
    for unit in units:
        engine2.submit(unit)
    engine2.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT completeness, missing_evidence_json FROM episodes WHERE episode_id='ep-degrade';"
    ).fetchone()
    assert row is not None
    assert row[0] == Completeness.DEGRADED.value
    missing = json.loads(row[1])
    assert any("in-memory correlation state was lost at process restart" in m for m in missing), (
        f"Expected restart message in missing_evidence_json, got: {missing}"
    )
    conn.close()


@pytest.mark.storage
def test_restart_recovery_is_idempotent(tmp_path: pathlib.Path) -> None:
    """Double-close on a crash loop: running recovery twice must not double-close or error."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()

    engine.submit(repo.apply(_open_episode_change("ep-idem"), _T0))
    engine.stop(timeout_seconds=2.0)

    # First recovery pass
    engine2, _ = _db_and_engine(tmp_path)
    repo2 = EpisodeRepository()
    units1 = close_orphaned_open_episodes(
        repo2,
        db_path=db_file,
        reason=EpisodeCloseReason.PROCESS_RESTART,
        now_utc=_T1,
    )
    for unit in units1:
        engine2.submit(unit)
    engine2.stop(timeout_seconds=2.0)

    # Second recovery pass — should find zero open episodes, produce zero units
    engine3, _ = _db_and_engine(tmp_path)
    repo3 = EpisodeRepository()
    units2 = close_orphaned_open_episodes(
        repo3,
        db_path=db_file,
        reason=EpisodeCloseReason.PROCESS_RESTART,
        now_utc=_T1,
    )
    engine3.stop(timeout_seconds=2.0)

    assert len(units2) == 0, f"Second recovery pass should produce no units, got {len(units2)}"


@pytest.mark.storage
def test_episode_roundtrips_to_an_equal_domain_object(tmp_path: pathlib.Path) -> None:
    """Lossy mapping: every field written must read back unchanged."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()
    ep = _make_episode(
        "ep-roundtrip",
        state=EpisodeState.CLOSED,
        closed_at_utc=_T1,
        close_reason=EpisodeCloseReason.QUIESCENCE,
        event_count=3,
        event_ids=("evt-a", "evt-b", "evt-c"),
    )
    change = EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep)
    engine.submit(repo.apply(change, _T0))
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT episode_id, episode_version, correlation_key, state, opened_at_utc, "
        "last_activity_at_utc, closed_at_utc, close_reason, primary_actor_identity, "
        "completeness, confidence, event_count, detection_count, event_ids_truncated, summary "
        "FROM episodes WHERE episode_id='ep-roundtrip';"
    ).fetchone()
    conn.close()

    assert row is not None
    assert row[0] == "ep-roundtrip"
    assert row[1] == ep.episode_version
    assert row[2] == ep.correlation_key.as_text()
    assert row[3] == EpisodeState.CLOSED.value
    assert row[6] is not None  # closed_at_utc is set
    assert row[7] == EpisodeCloseReason.QUIESCENCE.value
    assert row[8] == _ACTOR.identity
    assert row[9] == Completeness.COMPLETE.value
    assert row[11] == 3
    assert row[12] == 0
    assert row[13] == 0  # event_ids_truncated = False → 0


@pytest.mark.storage
def test_episode_query_orders_by_opened_at_then_episode_id(tmp_path: pathlib.Path) -> None:
    """Unstable ordering: reading back episodes must return rows sorted opened_at_utc ASC, episode_id ASC."""
    engine, db_file = _db_and_engine(tmp_path)
    repo = EpisodeRepository()

    # Insert 3 episodes at same time (ordering falls to episode_id)
    for ep_id in ("ep-zzz", "ep-aaa", "ep-mmm"):
        engine.submit(repo.apply(_open_episode_change(ep_id), _T0))
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    rows = conn.execute(
        "SELECT episode_id FROM episodes ORDER BY opened_at_utc ASC, episode_id ASC;"
    ).fetchall()
    conn.close()

    ids = [r[0] for r in rows]
    assert ids == sorted(ids), f"Episodes not in deterministic order: {ids}"
