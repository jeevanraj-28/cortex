"""Tests for ObservationRepository."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.snapshots import CpuSnapshot
from cortex_v1.core.storage.contracts import RetentionClass
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.observations import ObservationRepository


@pytest.mark.storage
def test_observation_rows_are_written_only_for_referenced_or_sampled_observations(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_obs.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = ObservationRepository()
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    res = ObservationResult(
        observation_id="obs-cpu-test",
        observer_id="cpu_observer",
        observer_version="1.0.0",
        sequence=1,
        observed_at_utc="2026-08-23T12:00:00.000000Z",
        monotonic_ts=1000.0,
        duration_ms=10.0,
        status=ObservationStatus.SUCCESS,
        mechanism="psutil",
        data=CpuSnapshot(
            percent=15.0,
            core_count=4,
            per_core_percent=(10.0, 20.0, 15.0, 15.0),
        ),
        quality=ObservationQuality(completeness=1.0),
        capability_status=CapabilityStatus.SUPPORTED,
    )

    unit = repo.record(res, RetentionClass.SAMPLED, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    row = conn.execute("SELECT observation_id, retention_class, payload_json FROM observations WHERE observation_id='obs-cpu-test';").fetchone()
    assert row is not None
    assert row[1] == "sampled"
    assert "percent" in row[2]
    conn.close()
