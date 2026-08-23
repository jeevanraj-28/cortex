"""Explicit bounded WAL checkpoint manager."""
from __future__ import annotations

import pathlib
import sqlite3

from cortex_v1.core.configuration import StorageConfig

__all__ = ["CheckpointManager"]


class CheckpointManager:
    """Monitors WAL size and executes bounded TRUNCATE checkpoints at throttled intervals."""

    def __init__(self, config: StorageConfig) -> None:
        self._threshold_bytes = config.checkpoint_threshold_bytes
        self._min_interval = config.min_checkpoint_interval_seconds
        self._last_checkpoint_monotonic: float = 0.0

    def maybe_checkpoint(
        self,
        conn: sqlite3.Connection,
        db_path: pathlib.Path,
        now_monotonic: float,
    ) -> bool:
        """Check WAL file size and run PRAGMA wal_checkpoint(TRUNCATE) if thresholds are met."""
        wal_path = pathlib.Path(f"{db_path}-wal")
        if not wal_path.exists():
            return False

        try:
            wal_size = wal_path.stat().st_size
        except OSError:
            return False

        if wal_size < self._threshold_bytes:
            return False

        if (now_monotonic - self._last_checkpoint_monotonic) < self._min_interval:
            return False

        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            self._last_checkpoint_monotonic = now_monotonic
            return True
        except sqlite3.Error:
            return False
