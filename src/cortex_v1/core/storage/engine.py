"""Unified StorageEngine managing writer, reader pool, degraded spill buffers, and locks."""
from __future__ import annotations

import collections
import contextlib
import logging
import os
import sqlite3
import threading
from collections.abc import Generator
from pathlib import Path
from typing import Any

from cortex_v1.core.clock import Clock, RandomGenerator, SystemClock, SystemRandom
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.contracts import StorageState
from cortex_v1.core.storage.errors import (
    AlreadyRunningError,
    StorageError,
    UnsupportedDatabasePathError,
)
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.readers import ReadOnlyConnectionPool
from cortex_v1.core.storage.writer import (
    StorageWriter,
    SubmitOutcome,
    WriteUnit,
)

logger = logging.getLogger(__name__)

__all__ = ["StorageEngine"]


class StorageEngine:
    """Central storage engine coordinating single writer, read pool, and degraded mode."""

    def __init__(
        self,
        config: StorageConfig,
        clock: Clock | None = None,
        random_gen: RandomGenerator | None = None,
    ) -> None:
        self._config = config
        path_str = str(config.database_path)
        if path_str.startswith(r"\\") or path_str.startswith("//"):
            self._db_path = config.database_path
        else:
            try:
                self._db_path = config.database_path.resolve()
            except OSError:
                self._db_path = config.database_path

        self._clock = clock or SystemClock()
        self._random = random_gen or SystemRandom()

        self._state = StorageState.STOPPED
        self._lock = threading.Lock()
        self._lock_file_handle: int | None = None
        self._lock_file_path = self._db_path.parent / "cortex.lock"

        self._writer: StorageWriter | None = None
        self._reader_pool: ReadOnlyConnectionPool | None = None
        self._spill_buffer: collections.deque[WriteUnit] = collections.deque(
            maxlen=config.spill_buffer_max_units
        )
        self._spilled_total = 0
        self._spill_dropped = 0
        self._degraded_logged = False

    def state(self) -> StorageState:
        """Current lifecycle state of the storage engine."""
        with self._lock:
            return self._state

    @property
    def writer(self) -> StorageWriter | None:
        return self._writer

    @property
    def config(self) -> StorageConfig:
        return self._config

    @property
    def db_path(self) -> Path:
        return self._db_path

    def stats(self) -> dict[str, int]:
        """Aggregate statistics reconciling write throughput, pool usage, and spill metrics."""
        with self._lock:
            writer_stats = self._writer.stats() if self._writer else {}
            submitted = writer_stats.get("submitted", 0) + self._spilled_total
            committed = writer_stats.get("committed", 0)
            retried = writer_stats.get("retried_then_committed", 0)
            rejected_full = writer_stats.get("rejected_full", 0)
            rejected_stopped = writer_stats.get("rejected_stopped", 0)
            failed = writer_stats.get("failed", 0)
            in_queue = writer_stats.get("in_queue", 0)

            return {
                "submitted": submitted,
                "committed": committed,
                "retried_then_committed": retried,
                "spilled": self._spilled_total,
                "spill_dropped": self._spill_dropped,
                "spill_buffered": len(self._spill_buffer),
                "rejected_full": rejected_full,
                "rejected_stopped": rejected_stopped,
                "failed": failed,
                "in_queue": in_queue,
                "wal_checkpoints": writer_stats.get("wal_checkpoints", 0),
            }

    def start(self) -> None:
        """Initialize database, run migrations, acquire process lock, and start workers."""
        with self._lock:
            if self._state == StorageState.HEALTHY:
                return

            self._validate_path(self._db_path)
            self._ensure_directory(self._db_path.parent)
            self._acquire_process_lock()

            # Initialize and migrate DB
            init_conn = sqlite3.connect(self._db_path, isolation_level=None)
            init_conn.execute("PRAGMA journal_mode = WAL;")
            init_conn.execute("PRAGMA synchronous = NORMAL;")
            init_conn.execute("PRAGMA busy_timeout = 5000;")
            init_conn.execute("PRAGMA foreign_keys = ON;")
            init_conn.execute("PRAGMA temp_store = MEMORY;")
            init_conn.execute("PRAGMA wal_autocheckpoint = 0;")
            Migrator().apply(init_conn, self._clock)
            init_conn.close()

            # Start writer
            self._writer = StorageWriter(
                self._config,
                clock=self._clock,
                random_gen=self._random,
                on_degraded=self.transition_degraded,
                db_path=self._db_path,
            )
            self._writer.start()

            # Detect current asyncio loop thread ID if present
            loop_thread_id = None
            try:
                import asyncio
                _ = asyncio.get_running_loop()
                # If running loop, this thread is the event loop thread
                loop_thread_id = threading.get_ident()
            except RuntimeError:
                pass

            # Start reader pool
            self._reader_pool = ReadOnlyConnectionPool(
                self._config,
                loop_thread_id=loop_thread_id,
                db_path=self._db_path,
            )

            self._state = StorageState.HEALTHY

    def stop(self, timeout_seconds: float = 5.0) -> None:
        """Idempotently shut down writer, connection pool, and release process locks."""
        with self._lock:
            if self._state == StorageState.STOPPED:
                return
            self._state = StorageState.STOPPED

        if self._writer:
            self._writer.stop(timeout_seconds=timeout_seconds)

        if self._reader_pool:
            self._reader_pool.close()

        self._release_process_lock()

    def submit(self, unit: WriteUnit) -> SubmitOutcome:
        """Submit a write unit to writer or spill buffer depending on health state."""
        with self._lock:
            if self._state == StorageState.STOPPED:
                return SubmitOutcome.REJECTED_STOPPED

            if self._state == StorageState.DEGRADED:
                self._spilled_total += 1
                if len(self._spill_buffer) >= self._config.spill_buffer_max_units:
                    self._spill_dropped += 1
                self._spill_buffer.append(unit)
                return SubmitOutcome.SPILLED

        if self._writer:
            return self._writer.submit(unit)
        return SubmitOutcome.REJECTED_STOPPED

    def execute_write_sync(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        """Synchronously execute a maintenance SQL statement."""
        if self._writer:
            self._writer.flush()
        conn = sqlite3.connect(self._db_path, timeout=5.0, isolation_level=None)
        conn.execute("PRAGMA busy_timeout = 5000;")
        try:
            conn.execute(sql, params)
        finally:
            conn.close()

    @contextlib.contextmanager
    def acquire_reader(self, timeout_seconds: float | None = None) -> Generator[sqlite3.Connection, None, None]:
        """Acquire a pooled read-only connection."""
        if not self._reader_pool:
            raise StorageError("StorageEngine is not started")
        with self._reader_pool.acquire(timeout_seconds=timeout_seconds) as conn:
            yield conn

    def transition_degraded(self, reason: str) -> None:
        """Transition storage engine to DEGRADED state with single-log throttling."""
        with self._lock:
            if self._state == StorageState.DEGRADED:
                return
            self._state = StorageState.DEGRADED
            if not self._degraded_logged:
                logger.error("Storage engine entered DEGRADED state: %s", reason)
                self._degraded_logged = True

    def recover(self) -> None:
        """Replay spilled units in insertion order and transition back to HEALTHY."""
        with self._lock:
            if self._state != StorageState.DEGRADED:
                return
            self._state = StorageState.RECOVERING

        # Replay units from spill buffer
        replayed_count = 0
        while self._spill_buffer:
            unit = self._spill_buffer.popleft()
            if self._writer:
                self._writer.submit(unit)
                replayed_count += 1

        if self._writer:
            self._writer.flush(timeout_seconds=5.0)

        with self._lock:
            self._state = StorageState.HEALTHY
            self._degraded_logged = False
        logger.info("Storage recovered to HEALTHY. Replayed %d spilled units.", replayed_count)

    def _validate_path(self, path: Path) -> None:
        path_str = str(path)
        if path_str.startswith(r"\\") or path_str.startswith("//"):
            raise UnsupportedDatabasePathError(
                f"UNC or network paths are not supported for SQLite database: {path}"
            )

    def _ensure_directory(self, parent: Path) -> None:
        parent.mkdir(parents=True, exist_ok=True)

    def _acquire_process_lock(self) -> None:
        lock_file = self._lock_file_path
        try:
            if os.name == "nt":
                import msvcrt
                fd = os.open(lock_file, os.O_RDWR | os.O_CREAT)
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    self._lock_file_handle = fd
                except (OSError, IOError) as lock_err:
                    os.close(fd)
                    raise AlreadyRunningError(f"Another Cortex daemon holds lock on {lock_file}") from lock_err
            else:
                import fcntl
                fd = os.open(lock_file, os.O_RDWR | os.O_CREAT, 0o600)
                try:
                    fcntl_flock = getattr(fcntl, "flock")
                    lock_ex = getattr(fcntl, "LOCK_EX")
                    lock_nb = getattr(fcntl, "LOCK_NB")
                    fcntl_flock(fd, lock_ex | lock_nb)
                    self._lock_file_handle = fd
                except (OSError, IOError) as lock_err:
                    os.close(fd)
                    raise AlreadyRunningError(f"Another Cortex daemon holds lock on {lock_file}") from lock_err
        except AlreadyRunningError:
            raise
        except Exception as exc:
            raise StorageError(f"Failed to acquire storage lock: {exc}") from exc

    def _release_process_lock(self) -> None:
        if self._lock_file_handle is not None:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self._lock_file_handle, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl_flock = getattr(fcntl, "flock")
                    lock_un = getattr(fcntl, "LOCK_UN")
                    fcntl_flock(self._lock_file_handle, lock_un)
                os.close(self._lock_file_handle)
            except Exception:
                pass
            self._lock_file_handle = None
            try:
                self._lock_file_path.unlink(missing_ok=True)
            except Exception:
                pass
