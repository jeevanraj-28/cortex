"""Self-monitoring domain contracts (§F.14).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from cortex_v1.core.storage.contracts import StorageState

__all__ = [
    "SelfIdentity",
    "SelfMetricsReader",
    "SelfMetricsSnapshot",
]


def _is_utc(dt: datetime) -> bool:
    if dt.tzinfo is None:
        return False
    offset = dt.utcoffset()
    return offset is not None and offset.total_seconds() == 0


@dataclass(frozen=True, slots=True)
class SelfIdentity:
    """Exact process identity of the running Cortex process."""

    pid: int
    create_time_epoch: float
    identity: str  # f"pid:{pid}@{create_time_epoch:.6f}"

    def __post_init__(self) -> None:
        if self.pid <= 0:
            raise ValueError(f"pid must be > 0, got {self.pid}")
        if self.create_time_epoch < 0.0:
            raise ValueError(f"create_time_epoch must be >= 0.0, got {self.create_time_epoch}")
        expected_id = f"pid:{self.pid}@{self.create_time_epoch:.6f}"
        if self.identity != expected_id:
            raise ValueError(f"identity mismatch: expected {expected_id!r}, got {self.identity!r}")


class SelfMetricsReader(Protocol):
    """Protocol for reading Cortex self process identity and resource usage."""

    def get_self_identity(self) -> SelfIdentity:
        ...

    def get_process_metrics(self) -> tuple[dict[str, Any], list[str]]:
        ...


@dataclass(frozen=True, slots=True)
class SelfMetricsSnapshot:
    """Snapshot of Cortex internal resource utilization and health (§F.14)."""

    captured_at_utc: datetime
    process_cpu_percent: float | None
    process_rss_bytes: int | None
    thread_count: int | None
    open_file_count: int | None  # None on Windows without permission. NEVER fabricated as 0.
    scheduler_drift_seconds: float | None
    bus_queue_depth: int
    bus_dropped_total: int
    storage_state: StorageState
    storage_queue_depth: int
    storage_write_latency_p50_ms: float | None
    storage_write_latency_p95_ms: float | None
    database_size_bytes: int | None
    wal_size_bytes: int | None
    open_episode_count: int
    notes: tuple[str, ...]  # one note per unavailable field, naming the field and why

    def __post_init__(self) -> None:
        if not _is_utc(self.captured_at_utc):
            raise ValueError("captured_at_utc must be timezone-aware UTC")
