"""Tests for the bounded read-only connection pool and thread violation guards."""
from __future__ import annotations

import asyncio
import pathlib
import sqlite3

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.errors import (
    StorageBusyError,
    StorageThreadViolationError,
)
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.readers import ReadOnlyConnectionPool


@pytest.mark.storage
def test_read_pool_is_bounded_and_acquire_times_out_with_storage_busy_error(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_pool.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    config = StorageConfig(database_path=db_file, read_pool_size=2, read_acquire_timeout_seconds=0.05)
    pool = ReadOnlyConnectionPool(config)

    # Acquire all 2 connections
    ctx1 = pool.acquire()
    _conn1 = ctx1.__enter__()

    ctx2 = pool.acquire()
    _conn2 = ctx2.__enter__()

    # Acquiring 3rd connection must timeout with StorageBusyError
    with pytest.raises(StorageBusyError):
        with pool.acquire(timeout_seconds=0.05):
            pass

    ctx1.__exit__(None, None, None)
    ctx2.__exit__(None, None, None)
    pool.close()


@pytest.mark.storage
def test_read_connection_is_read_only_and_write_attempt_raises(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_ro.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    config = StorageConfig(database_path=db_file, read_pool_size=2)
    pool = ReadOnlyConnectionPool(config)

    with pool.acquire() as ro_conn:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            ro_conn.execute(
                "INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                ("cap-1", "available", 0, "2026-08-23T12:00:00.000000Z"),
            )

    pool.close()


@pytest.mark.storage
def test_sqlite_call_on_event_loop_thread_raises_thread_violation(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_thread_guard.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())

    async def _async_test() -> None:
        engine.start()
        # Direct call on loop thread should raise
        with pytest.raises(StorageThreadViolationError):
            with engine.acquire_reader():
                pass
        engine.stop(timeout_seconds=2.0)

    asyncio.run(_async_test())
