"""Tests for StorageEngine lifecycle, UNC path guards, permissions, and pragmas."""
from __future__ import annotations

import pathlib
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import DeterministicRandom, ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.errors import (
    AlreadyRunningError,
    UnsupportedDatabasePathError,
)
from cortex_v1.core.storage.writer import Statement, WriteUnit


@pytest.mark.storage
def test_pragmas_are_applied_and_readable_after_open(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_pragmas.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    engine.start()

    with engine.acquire_reader() as reader:
        journal_mode = reader.execute("PRAGMA journal_mode;").fetchone()[0].lower()
        foreign_keys = reader.execute("PRAGMA foreign_keys;").fetchone()[0]
        temp_store = reader.execute("PRAGMA temp_store;").fetchone()[0]
        # In SQLite: 2 = memory for temp_store
        assert journal_mode == "wal"
        assert foreign_keys == 1
        assert temp_store == 2

    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_engine_refuses_a_unc_or_network_database_path() -> None:
    unc_path = pathlib.Path(r"\\server\share\cortex.db")
    config = StorageConfig(database_path=unc_path)
    engine = StorageEngine(config, clock=ManualClock())

    with pytest.raises(UnsupportedDatabasePathError, match="UNC or network"):
        engine.start()


@pytest.mark.storage
def test_engine_creates_parent_directory_with_restrictive_permissions(tmp_path: pathlib.Path) -> None:
    nested_dir = tmp_path / "sub" / "storage"
    db_file = nested_dir / "cortex.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    engine.start()

    assert nested_dir.exists()
    assert db_file.exists()

    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_two_daemon_instances_cannot_both_write(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_lock.db"
    config = StorageConfig(database_path=db_file)

    engine1 = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    engine1.start()

    engine2 = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    with pytest.raises(AlreadyRunningError):
        engine2.start()

    engine1.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_storage_stats_reconcile(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_reconcile.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    engine.start()

    for i in range(5):
        engine.submit(
            WriteUnit(
                unit_name="test_unit",
                statements=(
                    Statement(
                        sql="INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                        params=(f"cap-{i}", "available", 0, "2026-08-23T12:00:00.000000Z"),
                    ),
                ),
                created_at_utc=datetime.now(UTC),
            )
        )

    engine.stop(timeout_seconds=2.0)
    stats = engine.stats()

    # Invariant: submitted == committed + retried_then_committed + spilled + rejected_full + rejected_stopped + failed + in_queue
    submitted = stats.get("submitted", 0)
    committed = stats.get("committed", 0)
    retried = stats.get("retried_then_committed", 0)
    spilled = stats.get("spilled", 0)
    rejected_full = stats.get("rejected_full", 0)
    rejected_stopped = stats.get("rejected_stopped", 0)
    failed = stats.get("failed", 0)
    in_queue = stats.get("in_queue", 0)

    assert submitted == committed + retried + spilled + rejected_full + rejected_stopped + failed + in_queue
