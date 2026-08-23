"""Observation repository write path."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from cortex_v1.core.contracts import ObservationResult
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.contracts import RetentionClass
from cortex_v1.core.storage.writer import Statement, WriteUnit

__all__ = ["ObservationRepository"]

_INSERT_OBSERVATION_SQL = (
    "INSERT INTO observations ("
    "observation_id, observer_id, observer_version, sequence, observed_at_utc, "
    "monotonic_ts, duration_seconds, status, mechanism, capability_status, "
    "completeness, error_code, retention_class, payload_json"
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(observation_id) DO NOTHING;"
)


class ObservationRepository:
    """Synchronously creates WriteUnits for observation records."""

    def record(
        self,
        result: ObservationResult[Any],
        retention_class: RetentionClass,
        now_utc: datetime,
    ) -> WriteUnit:
        payload_json = canonical_json(result.data) if result.data is not None else None
        duration_seconds = (result.duration_ms / 1000.0) if result.duration_ms is not None else None

        stmt = Statement(
            sql=_INSERT_OBSERVATION_SQL,
            params=(
                result.observation_id,
                result.observer_id,
                result.observer_version,
                result.sequence,
                result.observed_at_utc,
                result.monotonic_ts,
                duration_seconds,
                result.status.value,
                result.mechanism,
                result.capability_status.value,
                result.quality.completeness if result.quality else None,
                result.error_code,
                retention_class.value,
                payload_json,
            ),
        )

        return WriteUnit(
            unit_name="record_observation",
            statements=(stmt,),
            created_at_utc=now_utc,
        )
