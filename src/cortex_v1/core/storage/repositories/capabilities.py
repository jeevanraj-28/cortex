"""Capability repository write path."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from cortex_v1.core.capability_probe import CapabilityProbeResult
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.core.storage.writer import Statement, WriteUnit

__all__ = ["CapabilityRepository"]

_UPSERT_CAPABILITY_SQL = (
    "INSERT INTO capabilities ("
    "capability_id, status, mechanism, requires_elevation, probed_at_utc, detail"
    ") VALUES (?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(capability_id) DO UPDATE SET "
    "status=excluded.status, "
    "mechanism=excluded.mechanism, "
    "requires_elevation=excluded.requires_elevation, "
    "probed_at_utc=excluded.probed_at_utc, "
    "detail=excluded.detail;"
)


class CapabilityRepository:
    """Synchronously creates WriteUnits for host capability records."""

    def upsert_probe_results(
        self,
        results: Sequence[CapabilityProbeResult],
        now_utc: datetime,
    ) -> WriteUnit:
        statements: list[Statement] = []
        for res in results:
            probed_at_str = format_utc(now_utc)
            statements.append(
                Statement(
                    sql=_UPSERT_CAPABILITY_SQL,
                    params=(
                        res.capability.value,
                        res.status.value,
                        res.mechanism,
                        1 if res.requires_elevation else 0,
                        probed_at_str,
                        res.reason,
                    ),
                )
            )

        return WriteUnit(
            unit_name="upsert_capability_probe_results",
            statements=tuple(statements),
            created_at_utc=now_utc,
        )
