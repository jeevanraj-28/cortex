"""Tests for the StorageWriter work queue, batching, retry, and transaction safety."""
from __future__ import annotations

import pathlib
import sqlite3
import time
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import DeterministicRandom, ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.writer import (
    Statement,
    StorageWriter,
    SubmitOutcome,
    WriteUnit,
)


@pytest.mark.storage
def test_writer_submit_is_non_blocking_and_returns_outcome(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_writer_submit.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    clock = ManualClock()
    config = StorageConfig(database_path=db_file, writer_queue_maxsize=10)
    writer = StorageWriter(config, clock=clock, random_gen=DeterministicRandom())
    writer.start()

    unit = WriteUnit(
        unit_name="test_insert",
        statements=(
            Statement(
                sql="INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                params=("cap-1", "available", 0, "2026-08-23T12:00:00.000000Z"),
            ),
        ),
        created_at_utc=datetime.now(UTC),
    )

    t0 = time.monotonic()
    outcome = writer.submit(unit)
    elapsed = time.monotonic() - t0
    assert outcome == SubmitOutcome.ACCEPTED
    assert elapsed < 0.05

    flushed = writer.flush(timeout_seconds=2.0)
    assert flushed is True

    # Verify write reached DB
    check_conn = sqlite3.connect(db_file)
    cursor = check_conn.execute("SELECT capability_id FROM capabilities WHERE capability_id='cap-1';")
    assert cursor.fetchone() is not None
    check_conn.close()

    writer.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_writer_queue_full_returns_rejected_and_increments_counter(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_queue_full.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    clock = ManualClock()
    config = StorageConfig(database_path=db_file, writer_queue_maxsize=2)
    writer = StorageWriter(config, clock=clock, random_gen=DeterministicRandom())
    # Don't start writer thread so queue fills up

    unit = WriteUnit(
        unit_name="test_insert",
        statements=(),
        created_at_utc=datetime.now(UTC),
    )

    assert writer.submit(unit) == SubmitOutcome.ACCEPTED
    assert writer.submit(unit) == SubmitOutcome.ACCEPTED
    assert writer.submit(unit) == SubmitOutcome.REJECTED_FULL

    stats = writer.stats()
    assert stats["rejected_full"] == 1
    assert stats["submitted"] == 3


@pytest.mark.storage
def test_writer_batches_units_into_one_transaction(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_batch.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    clock = ManualClock()
    config = StorageConfig(database_path=db_file, writer_max_batch_units=10)
    writer = StorageWriter(config, clock=clock, random_gen=DeterministicRandom())
    writer.start()

    for i in range(5):
        unit = WriteUnit(
            unit_name=f"test_batch_{i}",
            statements=(
                Statement(
                    sql="INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                    params=(f"cap-{i}", "available", 0, "2026-08-23T12:00:00.000000Z"),
                ),
            ),
            created_at_utc=datetime.now(UTC),
        )
        writer.submit(unit)

    writer.flush(timeout_seconds=2.0)
    writer.stop(timeout_seconds=2.0)

    check_conn = sqlite3.connect(db_file)
    cursor = check_conn.execute("SELECT COUNT(*) FROM capabilities;")
    assert cursor.fetchone()[0] == 5
    check_conn.close()


@pytest.mark.storage
def test_writer_rolls_back_the_whole_batch_on_a_failing_unit(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_poison.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    clock = ManualClock()
    config = StorageConfig(database_path=db_file, writer_max_batch_units=10)
    writer = StorageWriter(config, clock=clock, random_gen=DeterministicRandom())
    writer.start()

    # Good unit
    writer.submit(
        WriteUnit(
            unit_name="good_unit",
            statements=(
                Statement(
                    sql="INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                    params=("cap-good", "available", 0, "2026-08-23T12:00:00.000000Z"),
                ),
            ),
            created_at_utc=datetime.now(UTC),
        )
    )

    # Poison unit (violates schema)
    writer.submit(
        WriteUnit(
            unit_name="poison_unit",
            statements=(
                Statement(
                    sql="INSERT INTO capabilities (non_existent_column) VALUES (?);",
                    params=("bad",),
                ),
            ),
            created_at_utc=datetime.now(UTC),
        )
    )

    writer.flush(timeout_seconds=2.0)
    writer.stop(timeout_seconds=2.0)

    stats = writer.stats()
    assert stats["failed"] >= 1

    # The good unit should still have succeeded during individual unit retry!
    check_conn = sqlite3.connect(db_file)
    cursor = check_conn.execute("SELECT capability_id FROM capabilities WHERE capability_id='cap-good';")
    assert cursor.fetchone() is not None
    check_conn.close()


@pytest.mark.storage
def test_stop_is_idempotent_flushes_then_joins_the_writer_thread(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_stop.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    config = StorageConfig(database_path=db_file)
    writer = StorageWriter(config, clock=ManualClock(), random_gen=DeterministicRandom())
    writer.start()
    writer.stop(timeout_seconds=2.0)
    # 2nd stop must be a no-op
    writer.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_submit_after_stop_returns_rejected_and_does_not_hang(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_submit_after_stop.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    config = StorageConfig(database_path=db_file)
    writer = StorageWriter(config, clock=ManualClock(), random_gen=DeterministicRandom())
    writer.start()
    writer.stop(timeout_seconds=2.0)

    unit = WriteUnit(unit_name="after_stop", statements=(), created_at_utc=datetime.now(UTC))
    outcome = writer.submit(unit)
    assert outcome == SubmitOutcome.REJECTED_STOPPED
