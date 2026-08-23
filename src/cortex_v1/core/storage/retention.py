"""Retention pruner enforcing integrity guards, floors, bounds, and deterministic pass order."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import ClassVar

from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.configuration import RetentionConfig
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.timeformat import format_utc

__all__ = ["RetentionPruner"]


class RetentionPruner:
    """Synchronously executes multi-class retention pruning according to rules R1–R6."""

    PASS_ORDER: ClassVar[tuple[str, ...]] = (
        "health_metrics",
        "episodes",
        "detections",
        "events",
        "observation_payloads",
        "observations",
    )

    def __init__(
        self,
        engine: StorageEngine,
        config: RetentionConfig | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._engine = engine
        self._config = config or RetentionConfig()
        self._clock = clock or SystemClock()

    def prune(self, now_utc: datetime | None = None) -> dict[str, int]:
        """Execute a single deterministic pruning pass.

        Enforces:
        - R1: Explicit reference guards in WHERE clauses
        - R2: Cross-class reference auditability
        - R3: Exact counts written to health_metrics
        - R4: Row floors per table
        - R5: Per-pass delete bounds
        - R6: Fixed pass order
        """
        effective_now = now_utc or datetime.fromisoformat(self._clock.now_utc_iso()).astimezone(UTC)
        deleted_counts: dict[str, int] = {k: 0 for k in self.PASS_ORDER}

        # Flush any pending writer units first
        if self._engine.writer:
            self._engine.writer.flush()

        db_path = self._engine.config.database_path
        conn = sqlite3.connect(db_path, timeout=5.0, isolation_level=None)
        conn.execute("PRAGMA busy_timeout = 5000;")

        try:
            # 1. health_metrics
            deleted_counts["health_metrics"] = self._prune_health_metrics(conn, effective_now)

            # 2. episodes (closed only, not referenced by events or detections)
            deleted_counts["episodes"] = self._prune_episodes(conn, effective_now)

            # 3. detections (where episode_id IS NULL)
            deleted_counts["detections"] = self._prune_detections(conn, effective_now)

            # 4. events (where episode_id IS NULL and not cited by evidence_links)
            deleted_counts["events"] = self._prune_events(conn, effective_now)

            # 5. observation payloads nulled
            deleted_counts["observation_payloads"] = self._null_observation_payloads(conn, effective_now)

            # 6. observations (not cited by event_observation_links or evidence_links)
            deleted_counts["observations"] = self._prune_observations(conn, effective_now)

            # Record metrics to health_metrics (R3)
            recorded_at_str = format_utc(effective_now)
            for table_name, count in deleted_counts.items():
                metric_key = f"deleted_rows_{table_name}"
                conn.execute(
                    "INSERT INTO health_metrics (recorded_at_utc, metric_key, metric_value) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(recorded_at_utc, metric_key) DO UPDATE SET metric_value = excluded.metric_value;",
                    (recorded_at_str, metric_key, float(count)),
                )

        finally:
            conn.close()

        return deleted_counts

    def _prune_health_metrics(self, conn: sqlite3.Connection, now_utc: datetime) -> int:
        cutoff_dt = now_utc - timedelta(seconds=self._config.health_retention_seconds)
        cutoff_str = format_utc(cutoff_dt)

        total_rows = conn.execute("SELECT COUNT(*) FROM health_metrics;").fetchone()[0]
        max_deletable = max(0, total_rows - self._config.retention_floor_rows)
        limit = min(self._config.max_deletes_per_pass, max_deletable)
        if limit <= 0:
            return 0

        cursor = conn.execute(
            "DELETE FROM health_metrics WHERE (recorded_at_utc, metric_key) IN ("
            "  SELECT recorded_at_utc, metric_key FROM health_metrics "
            "  WHERE recorded_at_utc < ? "
            "  ORDER BY recorded_at_utc ASC "
            "  LIMIT ?"
            ");",
            (cutoff_str, limit),
        )
        return cursor.rowcount

    def _prune_episodes(self, conn: sqlite3.Connection, now_utc: datetime) -> int:
        cutoff_dt = now_utc - timedelta(seconds=self._config.episode_retention_seconds)
        cutoff_str = format_utc(cutoff_dt)

        total_rows = conn.execute("SELECT COUNT(*) FROM episodes;").fetchone()[0]
        max_deletable = max(0, total_rows - self._config.retention_floor_rows)
        limit = min(self._config.max_deletes_per_pass, max_deletable)
        if limit <= 0:
            return 0

        cursor = conn.execute(
            "DELETE FROM episodes WHERE episode_id IN ("
            "  SELECT episode_id FROM episodes "
            "  WHERE state IN ('closed', 'timed_out', 'merged') "
            "    AND closed_at_utc < ? "
            "    AND episode_id NOT IN ("
            "      SELECT episode_id FROM events WHERE episode_id IS NOT NULL "
            "      UNION "
            "      SELECT episode_id FROM detections WHERE episode_id IS NOT NULL"
            "    ) "
            "  ORDER BY opened_at_utc ASC "
            "  LIMIT ?"
            ");",
            (cutoff_str, limit),
        )
        return cursor.rowcount

    def _prune_detections(self, conn: sqlite3.Connection, now_utc: datetime) -> int:
        cutoff_dt = now_utc - timedelta(seconds=self._config.detection_retention_seconds)
        cutoff_str = format_utc(cutoff_dt)

        total_rows = conn.execute("SELECT COUNT(*) FROM detections;").fetchone()[0]
        max_deletable = max(0, total_rows - self._config.retention_floor_rows)
        limit = min(self._config.max_deletes_per_pass, max_deletable)
        if limit <= 0:
            return 0

        cursor = conn.execute(
            "DELETE FROM detections WHERE detection_id IN ("
            "  SELECT detection_id FROM detections "
            "  WHERE episode_id IS NULL "
            "    AND detected_at_utc < ? "
            "  ORDER BY detected_at_utc ASC "
            "  LIMIT ?"
            ");",
            (cutoff_str, limit),
        )
        return cursor.rowcount

    def _prune_events(self, conn: sqlite3.Connection, now_utc: datetime) -> int:
        cutoff_dt = now_utc - timedelta(seconds=self._config.event_retention_seconds)
        cutoff_str = format_utc(cutoff_dt)

        total_rows = conn.execute("SELECT COUNT(*) FROM events;").fetchone()[0]
        max_deletable = max(0, total_rows - self._config.retention_floor_rows)
        limit = min(self._config.max_deletes_per_pass, max_deletable)
        if limit <= 0:
            return 0

        cursor = conn.execute(
            "DELETE FROM events WHERE event_id IN ("
            "  SELECT event_id FROM events "
            "  WHERE episode_id IS NULL "
            "    AND occurred_at_utc < ? "
            "    AND event_id NOT IN ("
            "      SELECT identifier FROM evidence_links WHERE kind = 'event'"
            "    ) "
            "  ORDER BY occurred_at_utc ASC "
            "  LIMIT ?"
            ");",
            (cutoff_str, limit),
        )
        return cursor.rowcount

    def _null_observation_payloads(self, conn: sqlite3.Connection, now_utc: datetime) -> int:
        cutoff_dt = now_utc - timedelta(seconds=self._config.observation_payload_retention_seconds)
        cutoff_str = format_utc(cutoff_dt)

        total_rows = conn.execute("SELECT COUNT(*) FROM observations WHERE payload_json IS NOT NULL;").fetchone()[0]
        limit = min(self._config.max_deletes_per_pass, total_rows)
        if limit <= 0:
            return 0

        cursor = conn.execute(
            "UPDATE observations SET payload_json = NULL WHERE observation_id IN ("
            "  SELECT observation_id FROM observations "
            "  WHERE observed_at_utc < ? AND payload_json IS NOT NULL "
            "  ORDER BY observed_at_utc ASC "
            "  LIMIT ?"
            ");",
            (cutoff_str, limit),
        )
        return cursor.rowcount

    def _prune_observations(self, conn: sqlite3.Connection, now_utc: datetime) -> int:
        cutoff_dt = now_utc - timedelta(seconds=self._config.observation_retention_seconds)
        cutoff_str = format_utc(cutoff_dt)

        total_rows = conn.execute("SELECT COUNT(*) FROM observations;").fetchone()[0]
        max_deletable = max(0, total_rows - self._config.retention_floor_rows)
        limit = min(self._config.max_deletes_per_pass, max_deletable)
        if limit <= 0:
            return 0

        cursor = conn.execute(
            "DELETE FROM observations WHERE observation_id IN ("
            "  SELECT observation_id FROM observations "
            "  WHERE observed_at_utc < ? "
            "    AND observation_id NOT IN ("
            "      SELECT observation_id FROM event_observation_links "
            "      UNION "
            "      SELECT identifier FROM evidence_links WHERE kind = 'observation'"
            "    ) "
            "  ORDER BY observed_at_utc ASC "
            "  LIMIT ?"
            ");",
            (cutoff_str, limit),
        )
        return cursor.rowcount
