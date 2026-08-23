"""Bounded read-only connection pool and thread-affinity enforcement."""
from __future__ import annotations

import contextlib
import queue
import sqlite3
import threading
from collections.abc import Generator
from pathlib import Path

from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.errors import (
    StorageBusyError,
    StorageThreadViolationError,
)

__all__ = ["ReadOnlyConnectionPool"]


class ReadOnlyConnectionPool:
    """Thread-safe bounded pool of read-only SQLite connections."""

    def __init__(
        self,
        config: StorageConfig,
        loop_thread_id: int | None = None,
        db_path: Path | None = None,
    ) -> None:
        self._config = config
        self._db_path = db_path or config.database_path
        self._loop_thread_id = loop_thread_id
        self._pool: queue.Queue[sqlite3.Connection] = queue.Queue(maxsize=config.read_pool_size)
        self._connections: list[sqlite3.Connection] = []
        self._lock = threading.Lock()
        self._closed = False

        self._initialize_pool()

    def set_loop_thread_id(self, thread_id: int | None) -> None:
        """Register asyncio event loop thread ID to enforce thread safety."""
        self._loop_thread_id = thread_id

    def _initialize_pool(self) -> None:
        uri_path = self._db_path.as_posix()
        uri = f"file:{uri_path}?mode=ro"
        for _ in range(self._config.read_pool_size):
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False, isolation_level=None)
            conn.execute("PRAGMA busy_timeout = 5000;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA temp_store = MEMORY;")
            conn.execute("PRAGMA query_only = ON;")
            self._connections.append(conn)
            self._pool.put_nowait(conn)

    @contextlib.contextmanager
    def acquire(self, timeout_seconds: float | None = None) -> Generator[sqlite3.Connection, None, None]:
        """Acquire a read-only connection with thread verification and bounded timeout."""
        current_thread_id = threading.get_ident()
        if self._loop_thread_id is not None and current_thread_id == self._loop_thread_id:
            raise StorageThreadViolationError(
                f"SQLite connection requested directly on the asyncio event loop thread (id={current_thread_id}). "
                "Use asyncio.to_thread to run database operations on worker threads."
            )

        timeout = timeout_seconds if timeout_seconds is not None else self._config.read_acquire_timeout_seconds
        try:
            conn = self._pool.get(timeout=timeout)
        except queue.Empty as exc:
            raise StorageBusyError(
                f"Timed out after {timeout}s waiting for a read-only database connection from pool"
            ) from exc

        try:
            yield conn
        finally:
            self._pool.put_nowait(conn)

    def close(self) -> None:
        """Close all pooled read connections."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            while not self._pool.empty():
                try:
                    conn = self._pool.get_nowait()
                    conn.close()
                except queue.Empty:
                    break
            self._connections.clear()
