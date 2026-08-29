"""HTTP API handlers for closed recommendations (§F.10, §F.14, P5.12).

Handles:
- GET /v1/recommendations
- GET /v1/recommendations/{id}
"""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from cortex_v1.api.envelope import api_success_response
from cortex_v1.api.errors import problem_response
from cortex_v1.core.storage.repositories.recommendation_repository import (
    RecommendationRecord,
    RecommendationRepository,
)
from cortex_v1.core.storage.timeformat import format_utc

__all__ = ["RecommendationHandlers"]


def _record_to_dict(rec: RecommendationRecord) -> dict[str, object]:
    return {
        "recommendation_row_id": rec.recommendation_row_id,
        "recommendation_id": rec.recommendation_id,
        "request_id": rec.request_id,
        "created_at_utc": rec.created_at_utc,
        "package_fingerprint": rec.package_fingerprint,
        "risk_tier": rec.risk_tier,
        "reversibility": rec.reversibility,
        "template_id": rec.template_id,
        "slots": rec.slots,
        "evidence_ids": list(rec.evidence_ids),
        "confidence_band": rec.confidence_band,
        "stale_after_utc": rec.stale_after_utc,
    }


class RecommendationHandlers:
    """Handlers for recommendations endpoints."""

    def __init__(self, api_server: object) -> None:
        self._api_server = api_server

    def handle_list(
        self,
        raw_path: str,
        headers: dict[str, str],
        conn: sqlite3.Connection,
    ) -> tuple[int, str, bytes]:
        """Handle GET /v1/recommendations."""
        parsed = urlparse(raw_path)
        qs = parse_qs(parsed.query)

        risk_tier = qs.get("risk_tier", [None])[0]
        fresh_only_val = qs.get("fresh_only", ["false"])[0].lower()
        fresh_only = fresh_only_val in ("true", "1", "yes")

        limit_str = qs.get("limit", ["50"])[0]
        try:
            limit = int(limit_str)
        except ValueError:
            limit = 50

        cursor = qs.get("cursor", [None])[0]

        now_utc = datetime.now(tz=UTC)
        now_str = format_utc(now_utc)

        repo = RecommendationRepository(conn)
        records, next_cursor = repo.list_recommendations(
            risk_tier=risk_tier,
            fresh_only=fresh_only,
            now_utc_str=now_str if fresh_only else None,
            limit=limit,
            cursor=cursor,
        )

        items = [_record_to_dict(r) for r in records]
        payload = {
            "items": items,
            "next_cursor": next_cursor,
        }
        return api_success_response(payload, now_utc=now_utc)

    def handle_get(
        self,
        raw_path: str,
        headers: dict[str, str],
        conn: sqlite3.Connection,
    ) -> tuple[int, str, bytes]:
        """Handle GET /v1/recommendations/{id}."""
        parsed = urlparse(raw_path)
        path = parsed.path
        parts = path.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "v1" or parts[1] != "recommendations":
            return problem_response(
                404,
                "not_found",
                "Not Found",
                "E_NOT_FOUND",
                path,
            )

        rec_id = parts[2]
        repo = RecommendationRepository(conn)
        record = repo.get_recommendation(rec_id)
        if record is None:
            return problem_response(
                404,
                "not_found",
                "Recommendation Not Found",
                "E_NOT_FOUND",
                path,
                slots={"id": rec_id},
            )

        now_utc = datetime.now(tz=UTC)
        return api_success_response(_record_to_dict(record), now_utc=now_utc)
