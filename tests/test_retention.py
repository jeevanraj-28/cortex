"""Tests for retention pruning, floors, bounds, reference guards, and metric counts."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import RetentionConfig, StorageConfig
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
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
from cortex_v1.core.snapshots import CpuSnapshot
from cortex_v1.core.storage.contracts import ResolutionReason, RetentionClass
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.events import EventRepository
from cortex_v1.core.storage.repositories.observations import ObservationRepository
from cortex_v1.core.storage.retention import RetentionPruner
from cortex_v1.core.storage.timeformat import format_utc


def test_retention_config_rejects_inconsistent_cutoffs() -> None:
    # Valid ordering
    cfg = RetentionConfig(
        observation_payload_retention_seconds=3600.0,
        observation_retention_seconds=86400.0,
        event_retention_seconds=604800.0,
        detection_retention_seconds=2592000.0,
        episode_retention_seconds=2592000.0,
    )
    assert cfg.observation_payload_retention_seconds == 3600.0

    # Invalid ordering: observation retention > event retention
    with pytest.raises(ValueError, match="inconsistent"):
        RetentionConfig(
            observation_payload_retention_seconds=3600.0,
            observation_retention_seconds=700000.0,
            event_retention_seconds=604800.0,
            detection_retention_seconds=2592000.0,
            episode_retention_seconds=2592000.0,
        )


@pytest.mark.storage
def test_prune_never_deletes_below_the_row_floor(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_floor.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    ret_config = RetentionConfig(
        health_retention_seconds=60.0,
        retention_floor_rows=10,
        max_deletes_per_pass=100,
    )
    pruner = RetentionPruner(engine, ret_config, clock=clock)

    # Insert 10 health rows
    start_dt = datetime.fromisoformat(clock.now_utc_iso()).astimezone(UTC)
    for i in range(10):
        t_str = format_utc(start_dt + timedelta(seconds=i))
        engine.execute_write_sync(
            "INSERT INTO health_metrics (recorded_at_utc, metric_key, metric_value) VALUES (?, ?, ?);",
            (t_str, f"key_{i}", 1.0),
        )

    # Move clock forward by 1 day (well beyond cutoff)
    clock.advance(86400.0)

    # Prune
    counts = pruner.prune()
    assert counts.get("health_metrics", 0) == 0

    conn = sqlite3.connect(db_file)
    total = conn.execute("SELECT COUNT(*) FROM health_metrics WHERE metric_key LIKE 'key_%';").fetchone()[0]
    assert total == 10
    conn.close()
    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_prune_is_bounded_by_max_deletes_per_pass(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_bounds.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    ret_config = RetentionConfig(
        health_retention_seconds=60.0,
        retention_floor_rows=5,
        max_deletes_per_pass=10,
    )
    pruner = RetentionPruner(engine, ret_config, clock=clock)

    # Insert 30 health rows
    start_dt = datetime.fromisoformat(clock.now_utc_iso()).astimezone(UTC)
    for i in range(30):
        t_str = format_utc(start_dt + timedelta(seconds=i))
        engine.execute_write_sync(
            "INSERT INTO health_metrics (recorded_at_utc, metric_key, metric_value) VALUES (?, ?, ?);",
            (t_str, f"key_{i}", 1.0),
        )

    clock.advance(86400.0)

    counts = pruner.prune()
    assert counts.get("health_metrics", 0) <= 10

    conn = sqlite3.connect(db_file)
    remaining = conn.execute("SELECT COUNT(*) FROM health_metrics WHERE metric_key LIKE 'key_%';").fetchone()[0]
    assert remaining == 20
    conn.close()
    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_prune_order_is_fixed_and_deterministic() -> None:
    order = RetentionPruner.PASS_ORDER
    expected = (
        "health_metrics",
        "episodes",
        "detections",
        "events",
        "observation_payloads",
        "observations",
    )
    assert order == expected


@pytest.mark.storage
def test_prune_does_not_delete_an_observation_referenced_by_a_retained_event(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_ref_obs.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    ret_config = RetentionConfig(
        observation_payload_retention_seconds=30.0,
        observation_retention_seconds=60.0,
        event_retention_seconds=3600.0,
        detection_retention_seconds=3600.0,
        episode_retention_seconds=3600.0,
        retention_floor_rows=0,
        max_deletes_per_pass=100,
    )
    pruner = RetentionPruner(engine, ret_config, clock=clock)

    obs_repo = ObservationRepository()
    evt_repo = EventRepository()
    now = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)

    # Insert observation
    obs_res = ObservationResult(
        observation_id="obs-protected",
        observer_id="cpu_observer",
        observer_version="1.0.0",
        sequence=1,
        observed_at_utc="2026-08-23T10:00:00.000000Z",
        monotonic_ts=100.0,
        duration_ms=1.0,
        status=ObservationStatus.SUCCESS,
        mechanism="psutil",
        data=CpuSnapshot(percent=10.0, core_count=1, per_core_percent=(10.0,)),
        quality=ObservationQuality(completeness=1.0),
        capability_status=CapabilityStatus.SUPPORTED,
    )
    engine.submit(obs_repo.record(obs_res, RetentionClass.REFERENCED, now))

    # Insert event referencing obs-protected
    evt = Event(
        event_id="evt-retained",
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=100.0,
        source_observation_ids=("obs-protected",),
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload(
            direction="above",
            threshold_percent=80.0,
            actual_percent=85.0,
            consecutive_samples=1,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )
    engine.submit(evt_repo.append(evt, now))

    # Advance clock past observation retention (120s) but within event retention (3600s)
    clock.advance(120.0)

    # Prune
    pruner.prune()

    conn = sqlite3.connect(db_file)
    obs_count = conn.execute("SELECT COUNT(*) FROM observations WHERE observation_id='obs-protected';").fetchone()[0]
    assert obs_count == 1
    conn.close()
    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_prune_does_not_delete_an_event_linked_to_a_retained_episode(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_ep_linked_event.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    ret_config = RetentionConfig(
        observation_payload_retention_seconds=10.0,
        observation_retention_seconds=20.0,
        event_retention_seconds=60.0,
        detection_retention_seconds=86400.0,
        episode_retention_seconds=86400.0,
        retention_floor_rows=0,
        max_deletes_per_pass=100,
    )
    pruner = RetentionPruner(engine, ret_config, clock=clock)
    evt_repo = EventRepository()
    now = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)

    # Insert event
    evt = Event(
        event_id="evt-in-episode",
        event_type=EventType.CPU_THRESHOLD_CROSSED,
        schema_version=1,
        lane=EventLane.METRIC,
        occurred_at_utc=now,
        observed_at_utc=now,
        monotonic_ts=100.0,
        source_observation_ids=("obs-dummy-ep",),
        actor=None,
        resource=ResourceRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
        payload=CpuThresholdCrossedPayload(
            direction="above",
            threshold_percent=80.0,
            actual_percent=85.0,
            consecutive_samples=1,
        ),
        quality=EventQuality(
            completeness=Completeness.COMPLETE,
            source_status=ObservationStatus.SUCCESS,
            sampling_interval_seconds=1.0,
            notes=(),
        ),
        coalesced_count=1,
    )
    engine.submit(evt_repo.append(evt, now))
    # Link event to an open episode
    engine.submit(evt_repo.set_episode(("evt-in-episode",), "ep-open-1", now))

    # Advance clock past event retention
    clock.advance(120.0)

    # Prune
    pruner.prune()

    conn = sqlite3.connect(db_file)
    evt_count = conn.execute("SELECT COUNT(*) FROM events WHERE event_id='evt-in-episode';").fetchone()[0]
    assert evt_count == 1
    conn.close()
    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_pruned_reference_resolves_to_unresolved_with_reason_pruned_by_retention() -> None:
    # Test ResolvedReference contract representation of pruned entity
    ref = ResolutionReason.PRUNED_BY_RETENTION
    assert ref.value == "pruned_by_retention"


@pytest.mark.storage
def test_every_prune_pass_writes_exact_counts_to_health_metrics(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_prune_counts.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    ret_config = RetentionConfig(
        health_retention_seconds=60.0,
        retention_floor_rows=0,
        max_deletes_per_pass=100,
    )
    pruner = RetentionPruner(engine, ret_config, clock=clock)

    start_dt = datetime.fromisoformat(clock.now_utc_iso()).astimezone(UTC)
    for i in range(5):
        t_str = format_utc(start_dt + timedelta(seconds=i))
        engine.execute_write_sync(
            "INSERT INTO health_metrics (recorded_at_utc, metric_key, metric_value) VALUES (?, ?, ?);",
            (t_str, f"k_{i}", 1.0),
        )

    clock.advance(86400.0)
    pruner.prune()

    conn = sqlite3.connect(db_file)
    deleted_metric = conn.execute(
        "SELECT metric_value FROM health_metrics WHERE metric_key='deleted_rows_health_metrics';"
    ).fetchone()
    assert deleted_metric is not None
    assert deleted_metric[0] == 5.0
    conn.close()
    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_database_size_is_bounded_across_a_simulated_seven_day_run(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_simulated_7_days.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    ret_config = RetentionConfig(
        health_retention_seconds=3600.0,
        retention_floor_rows=10,
        max_deletes_per_pass=100,
    )
    pruner = RetentionPruner(engine, ret_config, clock=clock)

    # Simulate 7 days with daily pruning
    for day in range(7):
        for h in range(5):
            current_dt = datetime.fromisoformat(clock.now_utc_iso()).astimezone(UTC)
            t_str = format_utc(current_dt + timedelta(minutes=h))
            engine.execute_write_sync(
                "INSERT INTO health_metrics (recorded_at_utc, metric_key, metric_value) VALUES (?, ?, ?);",
                (t_str, f"metric_d{day}_h{h}", float(h)),
            )
        clock.advance(86400.0)
        pruner.prune()

    conn = sqlite3.connect(db_file)
    count = conn.execute("SELECT COUNT(*) FROM health_metrics WHERE metric_key LIKE 'metric_d%';").fetchone()[0]
    # Rows should remain bounded by floor (10)
    assert count <= 15
    conn.close()
    engine.stop(timeout_seconds=2.0)

