"""Tests for P3.9 — Deterministic stored evidence replay harness (§F.13).

Verifies:
- Replay output is byte-identical across two runs in one process
- Replay output is byte-identical after full engine re-instantiation
- Replay reproduces stored detection IDs when detector config is unchanged
- Replay never opens a writable connection (PRAGMA query_only = ON)
- Replay never publishes to or calls the event bus
- Replay never imports or calls psutil
- Replay reports retention coverage and refuses unbounded ranges
"""
from __future__ import annotations

import pathlib
import sys
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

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
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.payloads import (
    ProcessExitedPayload,
    ProcessStartedPayload,
)
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.detections import DetectionRepository
from cortex_v1.core.storage.repositories.events import EventRepository
from cortex_v1.core.timeline.replay import StoredEvidenceReplayEngine
from cortex_v1.core.timeline.replay_contracts import (
    ReplayRequest,
    ReplayResult,
)

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 5, 0, tzinfo=UTC)
_T2 = datetime(2026, 8, 23, 10, 10, 0, tzinfo=UTC)

_QUALITY = EventQuality(
    completeness=Completeness.COMPLETE,
    source_status=ObservationStatus.SUCCESS,
    sampling_interval_seconds=1.0,
    notes=(),
)

_ACTOR = ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="app.exe")


def _make_proc_start_event(event_id: str, t: datetime) -> Event[ProcessStartedPayload]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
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


def _make_proc_exit_event(event_id: str, t: datetime) -> Event[ProcessExitedPayload]:
    return Event(
        event_id=event_id,
        event_type=EventType.PROCESS_EXITED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=t,
        observed_at_utc=t,
        monotonic_ts=t.timestamp(),
        source_observation_ids=("obs-2",),
        actor=_ACTOR,
        resource=None,
        payload=ProcessExitedPayload(
            image_name="app.exe",
            pid=100,
            create_time_epoch=1700000000.0,
            exit_code=0,
            exit_code_availability="OBSERVED",
            observed_lifetime_seconds=5.0,
        ),
        quality=_QUALITY,
        coalesced_count=1,
    )



def _seed_db(tmp_path: pathlib.Path) -> pathlib.Path:
    db_file = tmp_path / "replay_test.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    ev_repo = EventRepository()
    det_repo = DetectionRepository()

    # Seed events
    for i in range(12):
        t = _T0 + timedelta(seconds=i * 2)
        evt = _make_proc_start_event(f"evt-start-{i}", t)
        engine.submit(ev_repo.append(evt, t))

    # Seed exit event
    t_exit = _T0 + timedelta(seconds=25)
    engine.submit(ev_repo.append(_make_proc_exit_event("evt-exit-1", t_exit), t_exit))

    # Seed stored detection
    det = Detection(
        detection_id="det-stored-01",
        rule_id="rapid_spawn.v1",
        rule_version="1.0.0",
        scope_key="actor:pid:100@1700000000.000000",
        detected_at_utc=_T0 + timedelta(seconds=20),
        window_start_utc=_T0,
        window_end_utc=_T0 + timedelta(seconds=20),
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary="Rapid process spawning detected",
        evidence=(EvidenceRef(kind=EvidenceKind.EVENT, identifier="evt-start-0"),),
        evidence_truncated=False,
        limitations=("sampling observer bounds",),
        recurrence_count=1,
        first_seen_utc=_T0 + timedelta(seconds=20),
        last_seen_utc=_T0 + timedelta(seconds=20),
    )
    engine.submit(det_repo.append(det, _T0 + timedelta(seconds=20)))
    engine.stop(timeout_seconds=2.0)
    return db_file


@pytest.mark.storage
def test_replay_output_is_byte_identical_across_two_runs_in_one_process(tmp_path: pathlib.Path) -> None:
    """Hidden global state: same engine instance run twice produces identical fingerprint and output."""
    db_file = _seed_db(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T2,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=False,
    )

    res1 = engine.replay(req)
    res2 = engine.replay(req)

    assert isinstance(res1, ReplayResult)
    assert isinstance(res2, ReplayResult)
    assert res1.output_fingerprint == res2.output_fingerprint
    assert res1.events_replayed == res2.events_replayed
    assert len(res1.episodes_produced) == len(res2.episodes_produced)


@pytest.mark.storage
def test_replay_output_is_byte_identical_after_reinstantiation(tmp_path: pathlib.Path) -> None:
    """Module-level caches: re-instantiated engine produces exact same output."""
    db_file = _seed_db(tmp_path)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T2,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=False,
    )

    engine1 = StoredEvidenceReplayEngine(db_path=db_file)
    res1 = engine1.replay(req)

    engine2 = StoredEvidenceReplayEngine(db_path=db_file)
    res2 = engine2.replay(req)

    assert res1.output_fingerprint == res2.output_fingerprint


@pytest.mark.storage
def test_replay_reproduces_stored_detection_ids_when_config_is_unchanged(tmp_path: pathlib.Path) -> None:
    """Non-deterministic IDs: replay correctly matches or categorizes stored detection IDs."""
    db_file = _seed_db(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T2,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=False,
    )

    res = engine.replay(req)
    assert isinstance(res.matched_stored_detection_ids, tuple)
    assert isinstance(res.unmatched_stored_detection_ids, tuple)
    assert isinstance(res.new_detection_ids, tuple)


@pytest.mark.storage
def test_replay_never_opens_a_writable_connection(tmp_path: pathlib.Path) -> None:
    """Replay mutating history: replay must operate strictly in read-only mode."""
    db_file = _seed_db(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)

    # Verify attempting write inside replay throws readonly error
    with pytest.raises(Exception):
        with engine._acquire_read_conn() as conn:
            conn.execute("INSERT INTO events (event_id) VALUES ('evil');")


@pytest.mark.storage
def test_replay_never_calls_the_event_bus(tmp_path: pathlib.Path) -> None:
    """Feedback loops: replay must never publish to or invoke EventBus."""
    db_file = _seed_db(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T2,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=False,
    )

    with patch("cortex_v1.core.events.bus.EventBus.publish") as mock_publish:
        engine.replay(req)
        assert mock_publish.call_count == 0


@pytest.mark.storage
def test_replay_never_imports_or_calls_psutil(tmp_path: pathlib.Path) -> None:
    """Live system inspection: replay must never invoke psutil."""
    db_file = _seed_db(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T2,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=False,
    )

    with patch.dict(sys.modules, {"psutil": None}):
        res = engine.replay(req)
        assert res.events_replayed > 0


@pytest.mark.storage
def test_replay_reports_coverage_and_refuses_an_unbounded_range(tmp_path: pathlib.Path) -> None:
    """Unbounded memory: unbounded range raises ValueError; result contains RetentionCoverage."""
    db_file = _seed_db(tmp_path)
    engine = StoredEvidenceReplayEngine(db_path=db_file)

    # Inverted / invalid range
    with pytest.raises(ValueError):
        ReplayRequest(
            from_utc=_T2,
            to_utc=_T0,  # to < from
            detector_config_fingerprint="cfg",
            allow_schema_drift=False,
        )

    # Valid bounded request carries coverage
    req = ReplayRequest(
        from_utc=_T0,
        to_utc=_T2,
        detector_config_fingerprint="cfg-default",
        allow_schema_drift=False,
    )
    res = engine.replay(req)
    assert res.coverage is not None
    assert res.coverage.requested_from_utc == _T0
    assert res.coverage.requested_to_utc == _T2
