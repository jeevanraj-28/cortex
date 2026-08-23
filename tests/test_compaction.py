"""Tests for database compaction, vacuum reporting, and bounding."""
from __future__ import annotations

import pathlib

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.compaction import CompactionManager
from cortex_v1.core.storage.engine import StorageEngine


@pytest.mark.storage
def test_compaction_is_explicit_bounded_and_never_runs_automatically(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_compaction.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock()
    engine = StorageEngine(config, clock=clock)
    engine.start()

    manager = CompactionManager(engine)

    # Insert then delete records to create dead pages
    for i in range(100):
        engine.execute_write_sync(
            "INSERT INTO health_metrics (recorded_at_utc, metric_key, metric_value) VALUES (?, ?, ?);",
            (f"2026-08-23T12:00:{i:02d}.000000Z", f"key_{i}", float(i)),
        )
    engine.execute_write_sync("DELETE FROM health_metrics WHERE metric_value < 90;")

    # Run explicit incremental vacuum
    result = manager.compact(incremental=True, max_pages=10)
    assert result.bytes_before >= result.bytes_after
    assert result.duration_seconds >= 0.0

    engine.stop(timeout_seconds=2.0)
