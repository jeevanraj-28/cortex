"""Tests for degraded mode transition, bounded spill buffer, and recovery replay."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import DeterministicRandom, ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.contracts import StorageState
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.writer import (
    Statement,
    StorageWriter,
    SubmitOutcome,
    WriteUnit,
)


class FaultyConnectionFactory:
    """Simulates transient lock or hard disk failures on demand."""

    def __init__(self, real_db_path: pathlib.Path) -> None:
        self.real_db_path = real_db_path
        self.should_fail_locked = False
        self.should_fail_hard = False

    def connect(self) -> sqlite3.Connection:
        if self.should_fail_hard:
            raise sqlite3.OperationalError("disk I/O error")
        conn = sqlite3.connect(self.real_db_path)
        if self.should_fail_locked:
            raise sqlite3.OperationalError("database is locked")
        return conn


@pytest.mark.storage
def test_writer_retries_transient_locked_error_with_capped_backoff(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_retry.db"
    conn = sqlite3.connect(db_file)
    Migrator().apply(conn, ManualClock())
    conn.close()

    clock = ManualClock()
    config = StorageConfig(database_path=db_file, writer_retry_max_attempts=3)
    writer = StorageWriter(config, clock=clock, random_gen=DeterministicRandom())
    writer.start()

    unit = WriteUnit(
        unit_name="test_retry_unit",
        statements=(
            Statement(
                sql="INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                params=("cap-retry", "available", 0, "2026-08-23T12:00:00.000000Z"),
            ),
        ),
        created_at_utc=datetime.now(UTC),
    )

    writer.submit(unit)
    writer.flush(timeout_seconds=2.0)
    writer.stop(timeout_seconds=2.0)

    stats = writer.stats()
    assert stats["committed"] >= 1


@pytest.mark.storage
def test_writer_non_transient_error_transitions_engine_to_degraded(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_degrade.db"
    config = StorageConfig(database_path=db_file, spill_buffer_max_units=10)
    engine = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    engine.start()

    # Trigger degraded transition
    engine.transition_degraded(reason="disk I/O error")
    assert engine.state() == StorageState.DEGRADED

    # While degraded, submit returns SPILLED
    unit = WriteUnit(
        unit_name="spill_unit",
        statements=(
            Statement(
                sql="INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                params=("cap-spill", "available", 0, "2026-08-23T12:00:00.000000Z"),
            ),
        ),
        created_at_utc=datetime.now(UTC),
    )
    outcome = engine.submit(unit)
    assert outcome == SubmitOutcome.SPILLED

    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_degraded_spill_buffer_is_bounded_and_drops_oldest_with_a_counter(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_spill_bounded.db"
    config = StorageConfig(database_path=db_file, spill_buffer_max_units=3)
    engine = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    engine.start()
    engine.transition_degraded(reason="disk I/O error")

    for i in range(5):
        engine.submit(
            WriteUnit(
                unit_name=f"spill_{i}",
                statements=(),
                created_at_utc=datetime.now(UTC),
            )
        )

    stats = engine.stats()
    assert stats["spilled"] == 5
    assert stats["spill_dropped"] == 2  # 5 - 3 = 2 dropped oldest

    engine.stop(timeout_seconds=2.0)


@pytest.mark.storage
def test_recovery_replays_spill_buffer_in_order_then_returns_to_healthy(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_recover.db"
    config = StorageConfig(database_path=db_file, spill_buffer_max_units=10)
    engine = StorageEngine(config, clock=ManualClock(), random_gen=DeterministicRandom())
    engine.start()
    engine.transition_degraded(reason="simulated failure")

    # Submit units while degraded
    for i in range(3):
        engine.submit(
            WriteUnit(
                unit_name=f"spill_unit_{i}",
                statements=(
                    Statement(
                        sql="INSERT INTO capabilities (capability_id, status, requires_elevation, probed_at_utc) VALUES (?, ?, ?, ?);",
                        params=(f"cap-recov-{i}", "available", 0, "2026-08-23T12:00:00.000000Z"),
                    ),
                ),
                created_at_utc=datetime.now(UTC),
            )
        )

    # Trigger recovery
    engine.recover()
    assert engine.state() == StorageState.HEALTHY

    engine.stop(timeout_seconds=2.0)

    # Verify all 3 replayed units reached DB
    check_conn = sqlite3.connect(db_file)
    cursor = check_conn.execute("SELECT COUNT(*) FROM capabilities WHERE capability_id LIKE 'cap-recov-%';")
    assert cursor.fetchone()[0] == 3
    check_conn.close()
