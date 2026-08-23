"""Observation rollup manager folding raw observations into aggregated metrics."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.timeformat import format_utc, parse_utc
from cortex_v1.core.storage.writer import Statement, WriteUnit

__all__ = ["ObservationRollupManager"]

_INSERT_ROLLUP_SQL = (
    "INSERT INTO observation_rollups ("
    "bucket_start_utc, bucket_seconds, observer_id, metric_name, sample_count, "
    "available_count, min, max, sum, created_at_utc"
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(bucket_start_utc, bucket_seconds, observer_id, metric_name) DO UPDATE SET "
    "sample_count=excluded.sample_count, "
    "available_count=excluded.available_count, "
    "min=excluded.min, "
    "max=excluded.max, "
    "sum=excluded.sum, "
    "created_at_utc=excluded.created_at_utc;"
)


def _extract_numeric_metrics(data: dict[str, Any], prefix: str = "") -> dict[str, float]:
    """Recursively extract numeric fields from dictionary."""
    metrics: dict[str, float] = {}
    for key, val in data.items():
        metric_name = f"{prefix}.{key}" if prefix else key
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            metrics[metric_name] = float(val)
        elif isinstance(val, dict):
            metrics.update(_extract_numeric_metrics(val, metric_name))
    return metrics


class ObservationRollupManager:
    """Aggregates raw observation payloads into bucketed rollups."""

    def __init__(self, engine: StorageEngine, clock: Clock | None = None) -> None:
        self._engine = engine
        self._clock = clock or SystemClock()

    def rollup_bucket(
        self,
        observer_id: str,
        bucket_start_utc: str,
        bucket_seconds: int,
        now_utc: datetime | None = None,
    ) -> WriteUnit:
        effective_now = now_utc or datetime.fromisoformat(self._clock.now_utc_iso()).astimezone(UTC)
        start_dt = parse_utc(bucket_start_utc)
        end_dt = start_dt + timedelta(seconds=bucket_seconds)
        end_str = format_utc(end_dt)

        # Read observations in bucket
        with self._engine.acquire_reader() as conn:
            rows = conn.execute(
                "SELECT status, payload_json FROM observations "
                "WHERE observer_id = ? AND observed_at_utc >= ? AND observed_at_utc < ? "
                "ORDER BY sequence ASC;",
                (observer_id, bucket_start_utc, end_str),
            ).fetchall()

        sample_count = len(rows)
        if sample_count == 0:
            return WriteUnit(
                unit_name="noop_observation_rollup",
                statements=(),
                created_at_utc=effective_now,
            )

        # Aggregate numeric metrics across samples
        metric_values: dict[str, list[float]] = defaultdict(list)
        all_metrics_seen: set[str] = set()

        for status_str, payload_json in rows:
            if payload_json is not None and status_str == "SUCCESS":
                try:
                    payload = json.loads(payload_json)
                    if isinstance(payload, dict):
                        extracted = _extract_numeric_metrics(payload)
                        for m_name, m_val in extracted.items():
                            metric_values[m_name].append(m_val)
                            all_metrics_seen.add(m_name)
                except Exception:
                    pass

        statements: list[Statement] = []
        created_at_str = format_utc(effective_now)

        if not all_metrics_seen:
            # When no numeric metrics were present or all were unavailable
            statements.append(
                Statement(
                    sql=_INSERT_ROLLUP_SQL,
                    params=(
                        bucket_start_utc,
                        bucket_seconds,
                        observer_id,
                        "default",
                        sample_count,
                        0,
                        None,
                        None,
                        None,
                        created_at_str,
                    ),
                )
            )
        else:
            for metric_name in sorted(all_metrics_seen):
                vals = metric_values.get(metric_name, [])
                available_count = len(vals)
                min_val = min(vals) if available_count > 0 else None
                max_val = max(vals) if available_count > 0 else None
                sum_val = sum(vals) if available_count > 0 else None

                statements.append(
                    Statement(
                        sql=_INSERT_ROLLUP_SQL,
                        params=(
                            bucket_start_utc,
                            bucket_seconds,
                            observer_id,
                            metric_name,
                            sample_count,
                            available_count,
                            min_val,
                            max_val,
                            sum_val,
                            created_at_str,
                        ),
                    )
                )

        unit = WriteUnit(
            unit_name="record_observation_rollup",
            statements=tuple(statements),
            created_at_utc=effective_now,
        )
        self._engine.submit(unit)
        return unit
