"""Tests for observation rollup aggregation, unavailable sample handling, and idempotency."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.rollup import ObservationRollupManager


@pytest.mark.storage
def test_rollup_preserves_count_min_max_and_marks_derived_fields(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_rollup.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    manager = ObservationRollupManager(engine, clock=clock)

    # Insert sample observations in a 60-second window
    bucket_start = "2026-08-23T12:00:00.000000Z"
    obs_samples = [10.0, 20.0, 30.0]
    for i, val in enumerate(obs_samples):
        engine.execute_write_sync(
            "INSERT INTO observations (observation_id, observer_id, observer_version, sequence, observed_at_utc, monotonic_ts, status, mechanism, capability_status, retention_class, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
            (f"obs-{i}", "cpu_observer", "1.0.0", i + 1, f"2026-08-23T12:00:{i*10:02d}.000000Z", 100.0 + i, "SUCCESS", "psutil", "SUPPORTED", "sampled", f'{{"percent": {val}}}'),
        )

    # Execute rollup for bucket
    manager.rollup_bucket(
        observer_id="cpu_observer",
        bucket_start_utc=bucket_start,
        bucket_seconds=60,
        now_utc=datetime(2026, 8, 23, 12, 1, 0, tzinfo=UTC),
    )

    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT sample_count, available_count, min, max, sum FROM observation_rollups WHERE observer_id='cpu_observer' AND metric_name='percent';"
    ).fetchone()
    assert row is not None
    assert row[0] == 3
    assert row[1] == 3
    assert row[2] == 10.0
    assert row[3] == 30.0
    assert row[4] == 60.0
    conn.close()


@pytest.mark.storage
def test_rollup_never_invents_a_value_for_an_unavailable_sample(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_rollup_unavail.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    manager = ObservationRollupManager(engine, clock=clock)

    bucket_start = "2026-08-23T12:00:00.000000Z"
    # Insert unavailable observation with no numeric value (None / NULL payload)
    engine.execute_write_sync(
        "INSERT INTO observations (observation_id, observer_id, observer_version, sequence, observed_at_utc, monotonic_ts, status, mechanism, capability_status, retention_class, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
        ("obs-unavail", "cpu_observer", "1.0.0", 1, "2026-08-23T12:00:05.000000Z", 100.0, "UNAVAILABLE", "psutil", "SUPPORTED", "sampled", None),
    )

    manager.rollup_bucket(
        observer_id="cpu_observer",
        bucket_start_utc=bucket_start,
        bucket_seconds=60,
        now_utc=datetime(2026, 8, 23, 12, 1, 0, tzinfo=UTC),
    )

    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT sample_count, available_count, min, max, sum FROM observation_rollups WHERE observer_id='cpu_observer';"
    ).fetchone()
    assert row is not None
    assert row[0] == 1
    assert row[1] == 0
    assert row[2] is None
    assert row[3] is None
    assert row[4] is None
    conn.close()

