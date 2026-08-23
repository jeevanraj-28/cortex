"""Tests for HealthRepository."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.health import HealthRepository


@pytest.mark.storage
def test_health_repository_records_metrics_correctly(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_health.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = HealthRepository()
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    metrics = {
        "memory_rss_bytes": 10485760.0,
        "storage_state": "healthy",
    }

    unit = repo.record(metrics, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    rows = conn.execute("SELECT metric_key, metric_value, metric_text FROM health_metrics ORDER BY metric_key ASC;").fetchall()
    assert len(rows) == 2
    assert rows[0] == ("memory_rss_bytes", 10485760.0, None)
    assert rows[1] == ("storage_state", None, "healthy")
    conn.close()
