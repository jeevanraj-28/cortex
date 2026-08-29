"""Reasoning persistence repository using atomic WriteUnits (§F.11).

TRUST: Repository methods produce WriteUnits executed exclusively through StorageWriter.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import TYPE_CHECKING, Any

from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.core.storage.writer import Statement, WriteUnit

if TYPE_CHECKING:
    from cortex_v1.reasoning.claims import GroundedResponse
    from cortex_v1.reasoning.contracts import (
        ModelStatus,
        ReasoningRequest,
    )

__all__ = ["ReasoningRepository"]

_INSERT_REQUEST_SQL = (
    "INSERT INTO reasoning_requests ("
    "request_id, question_kind, window_start_utc, window_end_utc, "
    "package_fingerprint, created_at_utc, status, error_detail, request_json"
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
    " ON CONFLICT(request_id) DO UPDATE SET"
    " status = excluded.status,"
    " error_detail = excluded.error_detail;"
)

_UPDATE_REQUEST_STATUS_SQL = (
    "UPDATE reasoning_requests SET status = ?, error_detail = ? WHERE request_id = ?;"
)

_INSERT_OUTCOME_SQL = (
    "INSERT INTO reasoning_outcomes ("
    "outcome_id, request_id, status, provider_id, provider_version, "
    "model_name, model_digest, evidence_state, claims_count, has_conclusion, "
    "conclusion_level, conclusion_confidence, dropped_unknown_ids, dropped_no_refs, "
    "dropped_language, downgraded_no_ref, downgraded_causal, downgraded_policy, "
    "truncated_strings, retry_used, cap_ids_json, claims_json, raw_model_response, "
    "elapsed_ms, created_at_utc"
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    " ON CONFLICT(outcome_id) DO UPDATE SET"
    " status = excluded.status,"
    " claims_json = excluded.claims_json;"
)

_SELECT_REQUEST_SQL = (
    "SELECT request_id, question_kind, window_start_utc, window_end_utc, "
    "package_fingerprint, created_at_utc, status, error_detail, request_json "
    "FROM reasoning_requests WHERE request_id = ?;"
)

_SELECT_OUTCOME_BY_REQUEST_SQL = (
    "SELECT outcome_id, request_id, status, provider_id, provider_version, "
    "model_name, model_digest, evidence_state, claims_count, has_conclusion, "
    "conclusion_level, conclusion_confidence, dropped_unknown_ids, dropped_no_refs, "
    "dropped_language, downgraded_no_ref, downgraded_causal, downgraded_policy, "
    "truncated_strings, retry_used, cap_ids_json, claims_json, raw_model_response, "
    "elapsed_ms, created_at_utc "
    "FROM reasoning_outcomes WHERE request_id = ? "
    "ORDER BY created_at_utc DESC LIMIT 1;"
)


class ReasoningRepository:
    """Repository producing WriteUnits for reasoning requests and outcomes."""

    def store_request(
        self,
        request: ReasoningRequest,
        *,
        status: str = "pending",
        error_detail: str | None = None,
        now_utc: datetime,
    ) -> WriteUnit:
        """Create a WriteUnit inserting a reasoning request."""
        req_payload = {
            "request_id": request.request_id,
            "question_kind": request.question_kind.value,
            "window_start_utc": request.package.window_start_utc,
            "window_end_utc": request.package.window_end_utc,
            "package_fingerprint": request.package.fingerprint,
        }
        stmt = Statement(
            sql=_INSERT_REQUEST_SQL,
            params=(
                request.request_id,
                request.question_kind.value,
                request.package.window_start_utc,
                request.package.window_end_utc,
                request.package.fingerprint,
                format_utc(now_utc),
                status,
                error_detail,
                canonical_json(req_payload),
            ),
        )
        return WriteUnit(
            unit_name="store_reasoning_request",
            statements=(stmt,),
            created_at_utc=now_utc,
        )

    def update_request_status(
        self,
        request_id: str,
        *,
        status: str,
        error_detail: str | None = None,
        now_utc: datetime,
    ) -> WriteUnit:
        """Create a WriteUnit updating request status."""
        stmt = Statement(
            sql=_UPDATE_REQUEST_STATUS_SQL,
            params=(status, error_detail, request_id),
        )
        return WriteUnit(
            unit_name="update_reasoning_request_status",
            statements=(stmt,),
            created_at_utc=now_utc,
        )

    def store_outcome(
        self,
        outcome_id: str,
        request_id: str,
        *,
        status: ModelStatus,
        provider_id: str,
        provider_version: str,
        model_name: str | None,
        model_digest: str | None,
        grounded: GroundedResponse,
        raw_model_response: str | None,
        elapsed_ms: int,
        now_utc: datetime,
    ) -> WriteUnit:
        """Create a WriteUnit persisting a reasoning outcome and integrity metadata."""
        claims_list = [
            {
                "level": c.level.value,
                "confidence": c.confidence,
                "statement": c.statement,
                "evidence_ids": list(c.evidence_ids),
            }
            for c in grounded.claims
        ]
        has_conclusion = 1 if grounded.conclusion is not None else 0
        conclusion_level = grounded.conclusion.level.value if grounded.conclusion else None
        conclusion_conf = grounded.conclusion.confidence if grounded.conclusion else None

        stmt = Statement(
            sql=_INSERT_OUTCOME_SQL,
            params=(
                outcome_id,
                request_id,
                status.value,
                provider_id,
                provider_version,
                model_name,
                model_digest,
                grounded.evidence_state.value,
                len(grounded.claims),
                has_conclusion,
                conclusion_level,
                conclusion_conf,
                grounded.integrity.dropped_unknown_evidence_id,
                grounded.integrity.dropped_no_surviving_reference,
                grounded.integrity.dropped_language_violation,
                grounded.integrity.downgraded_no_reference,
                grounded.integrity.downgraded_causal_unsupported,
                grounded.integrity.downgraded_by_policy,
                grounded.integrity.truncated_strings,
                1 if grounded.integrity.retry_used else 0,
                json.dumps(list(grounded.integrity.cap_ids)),
                json.dumps(claims_list),
                raw_model_response,
                elapsed_ms,
                format_utc(now_utc),
            ),
        )
        return WriteUnit(
            unit_name="store_reasoning_outcome",
            statements=(stmt,),
            created_at_utc=now_utc,
        )

    def get_request(self, conn: sqlite3.Connection, request_id: str) -> dict[str, Any] | None:
        """Fetch stored reasoning request row by request_id."""
        cursor = conn.execute(_SELECT_REQUEST_SQL, (request_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return {
            "request_id": row[0],
            "question_kind": row[1],
            "window_start_utc": row[2],
            "window_end_utc": row[3],
            "package_fingerprint": row[4],
            "created_at_utc": row[5],
            "status": row[6],
            "error_detail": row[7],
            "request_json": row[8],
        }

    def get_outcome(self, conn: sqlite3.Connection, request_id: str) -> dict[str, Any] | None:
        """Fetch latest stored reasoning outcome row by request_id."""
        cursor = conn.execute(_SELECT_OUTCOME_BY_REQUEST_SQL, (request_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return {
            "outcome_id": row[0],
            "request_id": row[1],
            "status": row[2],
            "provider_id": row[3],
            "provider_version": row[4],
            "model_name": row[5],
            "model_digest": row[6],
            "evidence_state": row[7],
            "claims_count": row[8],
            "has_conclusion": bool(row[9]),
            "conclusion_level": row[10],
            "conclusion_confidence": row[11],
            "dropped_unknown_ids": row[12],
            "dropped_no_refs": row[13],
            "dropped_language": row[14],
            "downgraded_no_ref": row[15],
            "downgraded_causal": row[16],
            "downgraded_policy": row[17],
            "truncated_strings": row[18],
            "retry_used": bool(row[19]),
            "cap_ids": json.loads(row[20]),
            "claims": json.loads(row[21]),
            "raw_model_response": row[22],
            "elapsed_ms": row[23],
            "created_at_utc": row[24],
        }
