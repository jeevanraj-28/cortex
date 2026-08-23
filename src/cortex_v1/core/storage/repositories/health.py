"""Health metrics repository write path."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.core.storage.writer import Statement, WriteUnit

__all__ = ["HealthRepository"]

_INSERT_HEALTH_METRIC_SQL = (
    "INSERT INTO health_metrics ("
    "recorded_at_utc, metric_key, metric_value, metric_text"
    ") VALUES (?, ?, ?, ?) "
    "ON CONFLICT(recorded_at_utc, metric_key) DO UPDATE SET "
    "metric_value=excluded.metric_value, "
    "metric_text=excluded.metric_text;"
)


class HealthRepository:
    """Synchronously creates WriteUnits for health metrics records."""

    def record(self, metrics: Mapping[str, float | str | None], now_utc: datetime) -> WriteUnit:
        recorded_at_str = format_utc(now_utc)
        statements: list[Statement] = []

        for key, val in metrics.items():
            if isinstance(val, (int, float)):
                val_num: float | None = float(val)
                val_str: str | None = None
            elif isinstance(val, str):
                val_num = None
                val_str = val
            else:
                val_num = None
                val_str = None

            statements.append(
                Statement(
                    sql=_INSERT_HEALTH_METRIC_SQL,
                    params=(recorded_at_str, key, val_num, val_str),
                )
            )

        return WriteUnit(
            unit_name="record_health_metrics",
            statements=tuple(statements),
            created_at_utc=now_utc,
        )
