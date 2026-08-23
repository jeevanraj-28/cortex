"""Explicit SQLite compaction and incremental vacuum manager."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

from cortex_v1.core.storage.engine import StorageEngine

__all__ = ["CompactionManager", "CompactionResult"]


@dataclass(frozen=True, slots=True)
class CompactionResult:
    """Outcome of an explicit database compaction run."""

    bytes_before: int
    bytes_after: int
    duration_seconds: float
    vacuum_type: str


class CompactionManager:
    """Executes explicit database page compaction on operator command."""

    def __init__(self, engine: StorageEngine) -> None:
        self._engine = engine

    def compact(self, incremental: bool = True, max_pages: int = 100) -> CompactionResult:
        """Run an explicit compaction pass. Never called on a timer."""
        db_path = self._engine.config.database_path
        bytes_before = os.path.getsize(db_path) if db_path.exists() else 0
        start_time = time.monotonic()

        if incremental:
            # Execute bounded incremental vacuum
            self._engine.execute_write_sync(f"PRAGMA incremental_vacuum({int(max_pages)});")
            vac_type = "incremental"
        else:
            # Full vacuum
            self._engine.execute_write_sync("VACUUM;")
            vac_type = "full"

        duration = time.monotonic() - start_time
        bytes_after = os.path.getsize(db_path) if db_path.exists() else 0

        return CompactionResult(
            bytes_before=bytes_before,
            bytes_after=bytes_after,
            duration_seconds=duration,
            vacuum_type=vac_type,
        )
