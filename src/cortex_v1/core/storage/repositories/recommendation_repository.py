"""Recommendation repository for SQLite persistence (§F.10, §F.15.2).

TRUST: Fully trusted storage repository enforcing parameterized queries and deterministic pagination.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Sequence

from cortex_v1.core.events.serialization import canonical_json

__all__ = [
    "RecommendationRecord",
    "RecommendationRepository",
]


@dataclass(frozen=True, slots=True)
class RecommendationRecord:
    """Stored recommendation domain record (§F.15.2)."""

    recommendation_row_id: str
    recommendation_id: str
    request_id: str | None
    created_at_utc: str
    package_fingerprint: str
    risk_tier: str
    reversibility: str
    template_id: str
    slots: dict[str, str]
    evidence_ids: tuple[str, ...]
    confidence_band: str
    stale_after_utc: str


class RecommendationRepository:
    """Repository managing recommendations table in SQLite."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection

    def insert_recommendation(self, record: RecommendationRecord) -> None:
        """Insert a single recommendation record."""
        self.insert_recommendations_batch((record,))

    def insert_recommendations_batch(self, records: Sequence[RecommendationRecord]) -> None:
        """Insert a batch of recommendation records atomically."""
        if not records:
            return

        stmt = """
        INSERT OR REPLACE INTO recommendations (
            recommendation_row_id,
            recommendation_id,
            request_id,
            created_at_utc,
            package_fingerprint,
            risk_tier,
            reversibility,
            template_id,
            slots_json,
            evidence_ids_json,
            confidence_band,
            stale_after_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        rows = [
            (
                r.recommendation_row_id,
                r.recommendation_id,
                r.request_id,
                r.created_at_utc,
                r.package_fingerprint,
                r.risk_tier,
                r.reversibility,
                r.template_id,
                canonical_json(r.slots),
                canonical_json(list(r.evidence_ids)),
                r.confidence_band,
                r.stale_after_utc,
            )
            for r in records
        ]
        self._conn.executemany(stmt, rows)
        self._conn.commit()

    def get_recommendation(self, recommendation_row_id: str) -> RecommendationRecord | None:
        """Fetch a recommendation record by recommendation_row_id."""
        stmt = """
        SELECT
            recommendation_row_id,
            recommendation_id,
            request_id,
            created_at_utc,
            package_fingerprint,
            risk_tier,
            reversibility,
            template_id,
            slots_json,
            evidence_ids_json,
            confidence_band,
            stale_after_utc
        FROM recommendations
        WHERE recommendation_row_id = ?;
        """
        cursor = self._conn.execute(stmt, (recommendation_row_id,))
        row = cursor.fetchone()
        if not row:
            return None

        return RecommendationRecord(
            recommendation_row_id=row[0],
            recommendation_id=row[1],
            request_id=row[2],
            created_at_utc=row[3],
            package_fingerprint=row[4],
            risk_tier=row[5],
            reversibility=row[6],
            template_id=row[7],
            slots=json.loads(row[8]),
            evidence_ids=tuple(json.loads(row[9])),
            confidence_band=row[10],
            stale_after_utc=row[11],
        )

    def list_recommendations(
        self,
        *,
        risk_tier: str | None = None,
        fresh_only: bool = False,
        now_utc_str: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[tuple[RecommendationRecord, ...], str | None]:
        """List recommendations with filtering and keyset pagination."""
        conditions: list[str] = []
        params: list[object] = []

        if risk_tier:
            conditions.append("risk_tier = ?")
            params.append(risk_tier)

        if fresh_only and now_utc_str:
            conditions.append("stale_after_utc > ?")
            params.append(now_utc_str)

        if cursor:
            # Cursor format: created_at_utc:recommendation_row_id
            parts = cursor.split(":", 1)
            if len(parts) == 2:
                c_ts, c_id = parts
                conditions.append("(created_at_utc < ? OR (created_at_utc = ? AND recommendation_row_id < ?))")
                params.extend([c_ts, c_ts, c_id])

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        bounded_limit = min(max(1, limit), 200)
        params.append(bounded_limit + 1)

        stmt = f"""
        SELECT
            recommendation_row_id,
            recommendation_id,
            request_id,
            created_at_utc,
            package_fingerprint,
            risk_tier,
            reversibility,
            template_id,
            slots_json,
            evidence_ids_json,
            confidence_band,
            stale_after_utc
        FROM recommendations
        {where_clause}
        ORDER BY created_at_utc DESC, recommendation_row_id DESC
        LIMIT ?;
        """
        cursor_res = self._conn.execute(stmt, params)
        rows = cursor_res.fetchall()

        results: list[RecommendationRecord] = []
        for row in rows[:bounded_limit]:
            results.append(
                RecommendationRecord(
                    recommendation_row_id=row[0],
                    recommendation_id=row[1],
                    request_id=row[2],
                    created_at_utc=row[3],
                    package_fingerprint=row[4],
                    risk_tier=row[5],
                    reversibility=row[6],
                    template_id=row[7],
                    slots=json.loads(row[8]),
                    evidence_ids=tuple(json.loads(row[9])),
                    confidence_band=row[10],
                    stale_after_utc=row[11],
                )
            )

        next_cursor: str | None = None
        if len(rows) > bounded_limit:
            last = results[-1]
            next_cursor = f"{last.created_at_utc}:{last.recommendation_row_id}"

        return tuple(results), next_cursor
