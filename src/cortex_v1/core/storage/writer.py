"""Thread-isolated SQLite writer with bounded queue, batching, and retry backoff."""
from __future__ import annotations

import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path

from cortex_v1.core.clock import Clock, RandomGenerator, SystemClock, SystemRandom
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.checkpoint import CheckpointManager

logger = logging.getLogger(__name__)

__all__ = [
    "Statement",
    "WriteUnit",
    "SubmitOutcome",
    "StorageWriter",
]


@dataclass(frozen=True, slots=True)
class Statement:
    """Individual parameterized SQL statement."""

    sql: str
    params: tuple[str | int | float | None, ...] = ()


@dataclass(frozen=True, slots=True)
class WriteUnit:
    """Unit of work containing one or more statements executed atomically in one transaction."""

    unit_name: str
    statements: tuple[Statement, ...]
    created_at_utc: datetime


class SubmitOutcome(str, Enum):
    """Submission result for a write unit."""

    ACCEPTED = "accepted"
    REJECTED_FULL = "rejected_full"
    REJECTED_STOPPED = "rejected_stopped"
    SPILLED = "spilled"


class StorageWriter:
    """Single writer thread managing an explicit bounded work queue and batch commits."""

    def __init__(
        self,
        config: StorageConfig,
        clock: Clock | None = None,
        random_gen: RandomGenerator | None = None,
        on_degraded: Callable[[str], None] | None = None,
        db_path: Path | None = None,
    ) -> None:
        self._config = config
        self._db_path = db_path or config.database_path
        self._clock = clock or SystemClock()
        self._random = random_gen or SystemRandom()
        self._on_degraded = on_degraded

        self._queue: queue.Queue[WriteUnit | None] = queue.Queue(maxsize=config.writer_queue_maxsize)
        self._thread: threading.Thread | None = None
        self._stopped = False
        self._lock = threading.Lock()
        self._flush_event = threading.Event()
        self._checkpoint_mgr = CheckpointManager(config)

        # Counters
        self._submitted = 0
        self._committed = 0
        self._retried_then_committed = 0
        self._rejected_full = 0
        self._rejected_stopped = 0
        self._failed = 0
        self._wal_checkpoints = 0

    def start(self) -> None:
        """Start the background writer worker thread."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopped = False
            self._thread = threading.Thread(target=self._worker_loop, name="cortex-storage-writer", daemon=True)
            self._thread.start()

    def submit(self, unit: WriteUnit) -> SubmitOutcome:
        """Non-blocking submit of a write unit."""
        with self._lock:
            if self._stopped:
                self._submitted += 1
                self._rejected_stopped += 1
                return SubmitOutcome.REJECTED_STOPPED

            self._submitted += 1
            try:
                self._queue.put_nowait(unit)
                return SubmitOutcome.ACCEPTED
            except queue.Full:
                self._rejected_full += 1
                return SubmitOutcome.REJECTED_FULL

    def flush(self, timeout_seconds: float = 5.0) -> bool:
        """Block until the queue is completely drained or timeout occurs."""
        deadline = time.monotonic() + timeout_seconds
        while not self._queue.empty():
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        return True

    def stop(self, timeout_seconds: float = 5.0) -> None:
        """Idempotently signal stop, drain remaining work, and join writer thread."""
        with self._lock:
            if self._stopped:
                return
            self._stopped = True

        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass

        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_seconds)

    def stats(self) -> dict[str, int]:
        """Return snapshot of writer statistics."""
        with self._lock:
            return {
                "submitted": self._submitted,
                "committed": self._committed,
                "retried_then_committed": self._retried_then_committed,
                "rejected_full": self._rejected_full,
                "rejected_stopped": self._rejected_stopped,
                "failed": self._failed,
                "in_queue": self._queue.qsize(),
                "wal_checkpoints": self._wal_checkpoints,
            }

    def _open_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, isolation_level=None)
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        conn.execute("PRAGMA wal_autocheckpoint = 0;")
        return conn

    def _worker_loop(self) -> None:
        try:
            conn = self._open_connection()
        except Exception as exc:
            logger.error("Failed to open writer connection: %s", exc)
            if self._on_degraded:
                self._on_degraded(str(exc))
            return

        while True:
            try:
                first_item = self._queue.get(timeout=0.1)
            except queue.Empty:
                if self._stopped:
                    break
                continue

            if first_item is None:
                break

            batch = [first_item]
            while len(batch) < self._config.writer_max_batch_units:
                try:
                    nxt = self._queue.get_nowait()
                    if nxt is None:
                        self._stopped = True
                        break
                    batch.append(nxt)
                except queue.Empty:
                    break

            self._process_batch(conn, batch)

            # Maybe checkpoint
            if self._checkpoint_mgr.maybe_checkpoint(conn, self._db_path, self._clock.monotonic()):
                with self._lock:
                    self._wal_checkpoints += 1

        try:
            conn.close()
        except Exception:
            pass

    def _process_batch(self, conn: sqlite3.Connection, batch: list[WriteUnit]) -> None:
        try:
            conn.execute("BEGIN IMMEDIATE;")
            for unit in batch:
                for stmt in unit.statements:
                    conn.execute(stmt.sql, stmt.params)
            conn.commit()
            with self._lock:
                self._committed += len(batch)
        except sqlite3.OperationalError as op_err:
            conn.rollback()
            err_msg = str(op_err).lower()
            if "locked" in err_msg or "busy" in err_msg:
                # Transient lock: retry batch unit-by-unit with backoff
                self._retry_batch_units(conn, batch)
            else:
                # Non-transient error
                logger.error("Non-transient storage error: %s", op_err)
                if self._on_degraded:
                    self._on_degraded(str(op_err))
                # Retry units individually to isolate bad unit
                self._execute_units_individually(conn, batch)
        except Exception:
            conn.rollback()
            # If batch had a poison unit, isolate it unit-by-unit
            self._execute_units_individually(conn, batch)

    def _execute_units_individually(self, conn: sqlite3.Connection, batch: list[WriteUnit]) -> None:
        for unit in batch:
            try:
                conn.execute("BEGIN IMMEDIATE;")
                for stmt in unit.statements:
                    conn.execute(stmt.sql, stmt.params)
                conn.commit()
                with self._lock:
                    self._committed += 1
            except Exception as exc:
                conn.rollback()
                logger.warning("Poison unit failed execution (%s): %s", unit.unit_name, exc)
                with self._lock:
                    self._failed += 1

    def _retry_batch_units(self, conn: sqlite3.Connection, batch: list[WriteUnit]) -> None:
        for unit in batch:
            success = False
            for attempt in range(self._config.writer_retry_max_attempts):
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    for stmt in unit.statements:
                        conn.execute(stmt.sql, stmt.params)
                    conn.commit()
                    success = True
                    with self._lock:
                        self._retried_then_committed += 1
                    break
                except sqlite3.OperationalError as op_err:
                    conn.rollback()
                    if attempt < self._config.writer_retry_max_attempts - 1:
                        backoff = min(0.01 * (2 ** attempt), self._config.writer_retry_cap_seconds)
                        jitter = self._random.uniform(0.0, backoff)
                        time.sleep(jitter)
                    else:
                        logger.error("Unit %s exceeded retry attempts: %s", unit.unit_name, op_err)
            if not success:
                with self._lock:
                    self._failed += 1
