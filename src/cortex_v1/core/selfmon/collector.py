"""Self-monitoring metrics collector and budget fact evaluator (§F.14).

Periodically samples Cortex internal health and process resource metrics,
evaluates measurements against the ADR-012 budget as facts (never alert storms),
and builds WriteUnits for persistence into health_metrics table.
"""
from __future__ import annotations

import pathlib
from datetime import datetime

from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.selfmon.contracts import (
    SelfIdentity,
    SelfMetricsReader,
    SelfMetricsSnapshot,
)
from cortex_v1.core.storage.contracts import StorageState
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.health import HealthRepository
from cortex_v1.core.storage.writer import WriteUnit

__all__ = [
    "SelfMonCollector",
    "ADR012_MAX_CPU_PERCENT",
    "ADR012_MAX_RSS_BYTES",
]

ADR012_MAX_CPU_PERCENT = 0.5
ADR012_MAX_RSS_BYTES = 45 * 1024 * 1024  # 47,185,920 bytes


class SelfMonCollector:
    """Collects internal metrics and emits facts against ADR-012 budget."""

    def __init__(
        self,
        self_identity: SelfIdentity,
        metrics_reader: SelfMetricsReader,
        storage_engine: StorageEngine | None = None,
        clock: Clock | None = None,
        min_interval_seconds: float = 10.0,
    ) -> None:
        self._identity = self_identity
        self._reader = metrics_reader
        self._engine = storage_engine
        self._clock = clock or SystemClock()
        self._min_interval = min_interval_seconds
        self._last_collected_at: datetime | None = None
        self._health_repo = HealthRepository()

    def collect_snapshot(self, now_utc: datetime) -> SelfMetricsSnapshot | None:
        """Sample self-process metrics if min_interval has elapsed since last sample."""
        if self._last_collected_at is not None:
            elapsed = (now_utc - self._last_collected_at).total_seconds()
            if elapsed < self._min_interval:
                return None

        self._last_collected_at = now_utc

        proc_metrics, notes = self._reader.get_process_metrics()

        # Gather storage and engine status if engine is available
        storage_state = StorageState.HEALTHY
        storage_queue_depth = 0
        db_size: int | None = None
        wal_size: int | None = None

        if self._engine is not None:
            try:
                stats = self._engine.stats()
                raw_state = stats.get("state")
                if isinstance(raw_state, StorageState):
                    storage_state = raw_state
                raw_qd = stats.get("queue_depth")
                if isinstance(raw_qd, int):
                    storage_queue_depth = raw_qd

                db_path = self._engine._config.database_path
                if db_path.exists():
                    db_size = db_path.stat().st_size
                wal_path = pathlib.Path(f"{db_path.as_posix()}-wal")
                if wal_path.exists():
                    wal_size = wal_path.stat().st_size
            except Exception as exc:
                notes.append(f"storage_metrics: unavailable ({exc})")

        return SelfMetricsSnapshot(
            captured_at_utc=now_utc,
            process_cpu_percent=proc_metrics.get("process_cpu_percent"),
            process_rss_bytes=proc_metrics.get("process_rss_bytes"),
            thread_count=proc_metrics.get("thread_count"),
            open_file_count=proc_metrics.get("open_file_count"),
            scheduler_drift_seconds=0.0,
            bus_queue_depth=0,
            bus_dropped_total=0,
            storage_state=storage_state,
            storage_queue_depth=storage_queue_depth,
            storage_write_latency_p50_ms=None,
            storage_write_latency_p95_ms=None,
            database_size_bytes=db_size,
            wal_size_bytes=wal_size,
            open_episode_count=0,
            notes=tuple(notes),
        )

    def evaluate_budget_facts(self, snapshot: SelfMetricsSnapshot) -> tuple[str, ...]:
        """Evaluate snapshot measurements against ADR-012 budget and format factual statements."""
        facts: list[str] = []

        if (
            snapshot.process_cpu_percent is not None
            and snapshot.process_cpu_percent > ADR012_MAX_CPU_PERCENT
        ):
            facts.append(
                f"cpu_percent={snapshot.process_cpu_percent:.2f}% exceeds the ADR-012 cortexd budget of {ADR012_MAX_CPU_PERCENT}%"
            )

        if (
            snapshot.process_rss_bytes is not None
            and snapshot.process_rss_bytes > ADR012_MAX_RSS_BYTES
        ):
            facts.append(
                f"rss_bytes={snapshot.process_rss_bytes} exceeds the ADR-012 cortexd budget of {ADR012_MAX_RSS_BYTES}"
            )

        return tuple(facts)

    def collect_and_record(self, now_utc: datetime) -> WriteUnit | None:
        """Sample metrics and return a WriteUnit to record metrics into health_metrics."""
        snapshot = self.collect_snapshot(now_utc)
        if snapshot is None:
            return None

        metrics: dict[str, float] = {}
        if snapshot.process_cpu_percent is not None:
            metrics["process.cpu_percent"] = float(snapshot.process_cpu_percent)
        if snapshot.process_rss_bytes is not None:
            metrics["process.rss_bytes"] = float(snapshot.process_rss_bytes)
        if snapshot.thread_count is not None:
            metrics["process.thread_count"] = float(snapshot.thread_count)
        if snapshot.open_file_count is not None:
            metrics["process.open_file_count"] = float(snapshot.open_file_count)

        if not metrics:
            return None

        return self._health_repo.record(metrics, now_utc)

