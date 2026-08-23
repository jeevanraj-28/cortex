"""Schema migration runner with SHA-256 checksum verification and transactional safety.
"""
from __future__ import annotations

import hashlib
import pathlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from cortex_v1.core.clock import Clock
from cortex_v1.core.storage.errors import (
    MigrationChecksumError,
    MigrationContiguityError,
    SchemaTooNewError,
)
from cortex_v1.core.storage.migrations import get_migrations_dir
from cortex_v1.core.storage.timeformat import format_utc

__all__ = [
    "MigrationFile",
    "Migrator",
]

_MIGRATION_FILE_RE = re.compile(r"^(\d{4})_([a-zA-Z0-9_]+)\.sql$")


@dataclass(frozen=True, slots=True)
class MigrationFile:
    """Discovered on-disk migration file."""

    version: int
    name: str
    path: pathlib.Path
    checksum: str
    sql: str


def _split_sql_statements(sql: str) -> list[str]:
    """Split SQL script into discrete statements stripped of leading/trailing whitespace."""
    statements: list[str] = []
    # Split by semicolon while preserving statements
    raw_statements = sql.split(";")
    for raw in raw_statements:
        stmt = raw.strip()
        if stmt:
            statements.append(stmt)
    return statements


class Migrator:
    """Discovers, validates, and applies schema migrations."""

    def __init__(self, migrations_dir: pathlib.Path | None = None) -> None:
        self._dir = migrations_dir or get_migrations_dir()

    def discover_migrations(self) -> tuple[MigrationFile, ...]:
        """Discover and validate all contiguous migration files from 0001."""
        if not self._dir.exists() or not self._dir.is_dir():
            return ()

        files: list[MigrationFile] = []
        for p in sorted(self._dir.glob("*.sql")):
            m = _MIGRATION_FILE_RE.match(p.name)
            if not m:
                continue
            version = int(m.group(1))
            name = p.name
            raw_bytes = p.read_bytes()
            checksum = hashlib.sha256(raw_bytes).hexdigest()
            sql = raw_bytes.decode("utf-8")
            files.append(
                MigrationFile(
                    version=version,
                    name=name,
                    path=p,
                    checksum=checksum,
                    sql=sql,
                )
            )

        # Validate contiguity
        for idx, mig in enumerate(files, start=1):
            if mig.version != idx:
                raise MigrationContiguityError(
                    f"Migration files must be numbered contiguously from 0001: expected {idx:04d}, got {mig.version:04d} ({mig.name})"
                )

        return tuple(files)

    def apply(self, conn: sqlite3.Connection, clock: Clock) -> tuple[int, ...]:
        """Apply all pending migrations inside transactions after checksum verification."""
        migrations = self.discover_migrations()
        max_file_version = max((m.version for m in migrations), default=0)

        # 1. Check if schema_migrations table exists
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations';"
        )
        has_migrations_table = cursor.fetchone() is not None

        applied_map: dict[int, tuple[str, str, str]] = {}
        if has_migrations_table:
            cursor = conn.execute(
                "SELECT version, name, applied_at, checksum FROM schema_migrations ORDER BY version ASC;"
            )
            for row in cursor.fetchall():
                applied_map[row[0]] = (row[1], row[2], row[3])

        max_applied_version = max(applied_map.keys(), default=0)
        if max_applied_version > max_file_version:
            raise SchemaTooNewError(
                f"Database schema version ({max_applied_version}) is newer than highest known migration file ({max_file_version})"
            )

        # 2. Validate checksums of previously applied migrations
        for mig in migrations:
            if mig.version in applied_map:
                stored_name, _, stored_checksum = applied_map[mig.version]
                if stored_checksum != mig.checksum:
                    raise MigrationChecksumError(
                        f"Checksum mismatch for migration {mig.version:04d} ({mig.name}): "
                        f"database has {stored_checksum}, file has {mig.checksum}"
                    )

        # 3. Apply pending migrations
        newly_applied: list[int] = []
        for mig in migrations:
            if mig.version not in applied_map:
                if hasattr(clock, "now_utc") and callable(clock.now_utc):
                    now_dt = clock.now_utc()
                elif hasattr(clock, "now_utc_iso") and callable(clock.now_utc_iso):
                    now_dt = datetime.fromisoformat(clock.now_utc_iso())
                else:
                    now_dt = datetime.now(UTC)
                applied_at_str = format_utc(now_dt)

                statements = _split_sql_statements(mig.sql)
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    for stmt in statements:
                        conn.execute(stmt)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, applied_at, checksum) VALUES (?, ?, ?, ?);",
                        (mig.version, mig.name, applied_at_str, mig.checksum),
                    )
                    conn.commit()
                    newly_applied.append(mig.version)
                except Exception:
                    conn.rollback()
                    raise

        return tuple(newly_applied)
