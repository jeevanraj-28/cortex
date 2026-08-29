"""Tests for migration runner discovery, checksum integrity, and transactional application."""
from __future__ import annotations

import pathlib
import sqlite3

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.storage.errors import (
    MigrationChecksumError,
    SchemaTooNewError,
)
from cortex_v1.core.storage.migrator import Migrator


@pytest.mark.storage
def test_migration_files_are_numbered_contiguously_from_0001() -> None:
    migrator = Migrator()
    migrations = migrator.discover_migrations()
    assert len(migrations) > 0

    for idx, mig in enumerate(migrations, start=1):
        assert mig.version == idx, f"Migration version gap or out-of-order: expected {idx}, got {mig.version}"


@pytest.mark.storage
def test_migration_checksum_mismatch_raises_and_does_not_apply(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_tamper.db"
    conn = sqlite3.connect(db_file)
    clock = ManualClock()

    migrator = Migrator()
    migrator.apply(conn, clock)

    # Corrupt the stored checksum
    conn.execute("UPDATE schema_migrations SET checksum = 'tampered_hash' WHERE version = 1;")
    conn.commit()

    # Re-running migrator must raise MigrationChecksumError
    with pytest.raises(MigrationChecksumError):
        migrator.apply(conn, clock)

    conn.close()


@pytest.mark.storage
def test_migrator_is_idempotent_when_run_twice(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_idempotent.db"
    conn = sqlite3.connect(db_file)
    clock = ManualClock()

    migrator = Migrator()
    discovered = [m.version for m in migrator.discover_migrations()]
    applied_first = migrator.apply(conn, clock)
    assert len(applied_first) == len(discovered)
    assert applied_first == tuple(discovered)

    applied_second = migrator.apply(conn, clock)
    assert len(applied_second) == 0


    conn.close()


@pytest.mark.storage
def test_migrator_applies_in_a_single_transaction_and_rolls_back_on_error(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_rollback.db"
    conn = sqlite3.connect(db_file)
    clock = ManualClock()

    # Create dummy broken migration directory
    broken_dir = tmp_path / "migrations"
    broken_dir.mkdir()
    (broken_dir / "0001_initial.sql").write_text(
        "CREATE TABLE test_table (id INTEGER PRIMARY KEY);\nINVALID SQL SYNTAX HERE;",
        encoding="utf-8",
    )

    broken_migrator = Migrator(migrations_dir=broken_dir)
    with pytest.raises(Exception):
        broken_migrator.apply(conn, clock)

    # Assert test_table was NOT created due to transaction rollback
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='test_table';")
    assert cursor.fetchone() is None

    conn.close()


@pytest.mark.storage
def test_migrator_refuses_a_database_from_a_newer_schema_version(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_newer.db"
    conn = sqlite3.connect(db_file)
    clock = ManualClock()

    migrator = Migrator()
    migrator.apply(conn, clock)

    # Insert a fake future version 999
    conn.execute(
        "INSERT INTO schema_migrations (version, name, applied_at, checksum) VALUES (?, ?, ?, ?);",
        (999, "9999_future.sql", "2026-08-23T12:00:00.000000Z", "fakehash"),
    )
    conn.commit()

    with pytest.raises(SchemaTooNewError):
        migrator.apply(conn, clock)

    conn.close()
