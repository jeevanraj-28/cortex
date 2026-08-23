"""Tests for bounded explicit WAL checkpointing and interval throttling."""
from __future__ import annotations

import pathlib
import sqlite3

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.checkpoint import CheckpointManager
from cortex_v1.core.storage.migrator import Migrator


@pytest.mark.storage
def test_checkpoint_runs_only_above_threshold_and_respects_min_interval(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_ckpt.db"
    conn = sqlite3.connect(db_file)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA wal_autocheckpoint = 0;")
    Migrator().apply(conn, ManualClock())
    conn.close()

    clock = ManualClock(start_monotonic=1000.0)
    config = StorageConfig(
        database_path=db_file,
        checkpoint_threshold_bytes=100,  # low threshold
        min_checkpoint_interval_seconds=30.0,
    )
    mgr = CheckpointManager(config)

    # Fake WAL file exists
    wal_file = tmp_path / "test_ckpt.db-wal"
    wal_file.write_bytes(b"x" * 200)

    db_conn = sqlite3.connect(db_file)
    # 1. First run should checkpoint because size > 100
    did_ckpt = mgr.maybe_checkpoint(db_conn, db_file, clock.monotonic())
    assert did_ckpt is True

    # 2. Immediate run within 30s interval should NOT checkpoint even if size > 100
    wal_file.write_bytes(b"x" * 200)
    clock.advance(10.0)
    did_ckpt = mgr.maybe_checkpoint(db_conn, db_file, clock.monotonic())
    assert did_ckpt is False

    # 3. Run after advancing past min_checkpoint_interval_seconds SHOULD checkpoint
    clock.advance(25.0)
    did_ckpt = mgr.maybe_checkpoint(db_conn, db_file, clock.monotonic())
    assert did_ckpt is True

    db_conn.close()
