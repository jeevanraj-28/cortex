"""HTTP API handlers for reasoning and model status endpoints (§F.14).

Handles:
- POST /v1/reason
- GET /v1/reason/{request_id}
- GET /v1/model/status
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from cortex_v1.api.envelope import api_success_response
from cortex_v1.api.errors import problem_response
from cortex_v1.core.clock import SystemClock
from cortex_v1.core.configuration import ModelConfig, ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.storage.repositories.reasoning_repository import ReasoningRepository
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.reasoning.contracts import (
    EvidenceBundle,
    GapKind,
    QuestionKind,
    RawGapCandidate,
    ReasoningProvider,
    ReasoningRequest,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.providers.null import NullReasoner
from cortex_v1.reasoning.worker import ReasoningWorker

__all__ = ["ReasonHandlers"]

_MAX_RANGE_SECONDS = 86400


def _parse_iso_utc(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        return dt.astimezone(UTC)
    except Exception:
        return None



class ReasonHandlers:
    """Dispatches and executes reasoning API requests."""

    def __init__(
        self,
        reasoning_config: ReasoningConfig | None = None,
        model_config: ModelConfig | None = None,
        reasoning_provider: ReasoningProvider | None = None,
        reasoning_worker: ReasoningWorker | None = None,
        storage_engine: Any | None = None,
    ) -> None:
        self._reasoning_config = reasoning_config or ReasoningConfig()
        self._model_config = model_config or ModelConfig()
        self._provider = reasoning_provider or NullReasoner()
        self._worker = reasoning_worker
        self._storage_engine = storage_engine
        self._repo = ReasoningRepository()


    def handle_model_status(self, now_utc: datetime) -> tuple[int, str, bytes]:
        """GET /v1/model/status."""
        probe = self._provider.probe()
        data = {
            "provider_id": probe.provider_id,
            "provider_version": probe.provider_version,
            "model_status": probe.status.value,
            "model_name": probe.model_name or self._model_config.name or None,
            "model_digest": probe.model_digest or self._model_config.digest or None,
            "detail": probe.detail,
        }
        return api_success_response(data, now_utc=now_utc)

    def handle_get_reason(self, request_id: str, conn: Any, now_utc: datetime) -> tuple[int, str, bytes]:
        """GET /v1/reason/{request_id}."""
        req_row = self._repo.get_request(conn, request_id)
        if req_row is None:
            return problem_response(
                404,
                "not_found",
                "Reasoning Request Not Found",
                "E_NOT_FOUND",
                f"/v1/reason/{request_id}",
            )

        outcome_row = self._repo.get_outcome(conn, request_id)
        if outcome_row is None:
            # Still in progress or pending
            data = {
                "request_id": request_id,
                "status": req_row.get("status", "pending"),
                "question_kind": req_row.get("question_kind"),
                "window_start_utc": req_row.get("window_start_utc"),
                "window_end_utc": req_row.get("window_end_utc"),
            }
            return api_success_response(data, now_utc=now_utc)

        data = {
            "request_id": request_id,
            "outcome_id": outcome_row["outcome_id"],
            "status": req_row.get("status", "completed"),
            "provider_id": outcome_row["provider_id"],
            "provider_version": outcome_row["provider_version"],
            "model_status": outcome_row["status"],
            "evidence_state": outcome_row["evidence_state"],
            "claims": outcome_row["claims"],
            "has_conclusion": outcome_row["has_conclusion"],
            "conclusion_level": outcome_row["conclusion_level"],
            "conclusion_confidence": outcome_row["conclusion_confidence"],
            "integrity": {
                "dropped_unknown_evidence_id": outcome_row["dropped_unknown_ids"],
                "dropped_no_surviving_reference": outcome_row["dropped_no_refs"],
                "dropped_language_violation": outcome_row["dropped_language"],
                "downgraded_no_reference": outcome_row["downgraded_no_ref"],
                "downgraded_causal_unsupported": outcome_row["downgraded_causal"],
                "downgraded_by_policy": outcome_row["downgraded_policy"],
                "truncated_strings": outcome_row["truncated_strings"],
                "retry_used": outcome_row["retry_used"],
                "cap_ids": outcome_row["cap_ids"],
            },
            "elapsed_ms": outcome_row["elapsed_ms"],
        }
        return api_success_response(data, now_utc=now_utc)

    def handle_post_reason(self, body_bytes: bytes, conn: Any, now_utc: datetime) -> tuple[int, str, bytes]:
        """POST /v1/reason."""
        if not body_bytes:
            return problem_response(400, "invalid_parameter", "Empty Request Body", "E_INVALID_PARAM", "/v1/reason")

        try:
            body = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            return problem_response(400, "invalid_json", "Invalid JSON", "E_INVALID_JSON", "/v1/reason")

        if not isinstance(body, dict):
            return problem_response(400, "invalid_parameter", "Body must be JSON object", "E_INVALID_PARAM", "/v1/reason")

        question_kind_raw = body.get("question_kind")
        if not question_kind_raw:
            return problem_response(400, "invalid_parameter", "Missing question_kind", "E_INVALID_PARAM", "/v1/reason")

        try:
            question_kind = QuestionKind(question_kind_raw)
        except ValueError:
            return problem_response(
                400,
                "invalid_parameter",
                f"Unknown question_kind: {question_kind_raw}",
                "E_INVALID_PARAM",
                "/v1/reason",
            )

        from_raw = body.get("from") or body.get("from_utc")
        to_raw = body.get("to") or body.get("to_utc")
        from_dt = _parse_iso_utc(from_raw)
        to_dt = _parse_iso_utc(to_raw)

        if not from_dt or not to_dt:
            return problem_response(400, "invalid_parameter", "Invalid ISO timestamp for from/to", "E_INVALID_PARAM", "/v1/reason")

        if to_dt <= from_dt:
            return problem_response(400, "invalid_parameter", "'to' must be strictly after 'from'", "E_INVALID_PARAM", "/v1/reason")

        duration_sec = (to_dt - from_dt).total_seconds()
        if duration_sec > _MAX_RANGE_SECONDS:
            return problem_response(
                400,
                "invalid_parameter",
                f"Range exceeds max_range_seconds ({_MAX_RANGE_SECONDS})",
                "E_INVALID_PARAM",
                "/v1/reason",
            )

        # Build evidence package
        bundle = EvidenceBundle(
            window_start_utc=format_utc(from_dt),
            window_end_utc=format_utc(to_dt),
            items=(),

            gaps=(
                RawGapCandidate(
                    gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                    subject="window",
                    template_id="GAP_NONE",
                    slots={},
                ),
            ),
        )
        clock = SystemClock()
        package = build_evidence_package(
            bundle,
            question_kind=question_kind,
            config=self._reasoning_config,
            clock=clock,
            id_generator=SequentialIdGenerator(),
        )
        req_id = f"req-{uuid.uuid4().hex[:12]}"
        request = ReasoningRequest(
            request_id=req_id,
            question_kind=question_kind,
            package=package,
        )

        if self._worker is not None:
            submit_res = self._worker.submit(request)
            if not submit_res.accepted:
                return problem_response(
                    503,
                    "server_busy",
                    "Reasoning Worker Queue Full",
                    "E_SERVER_BUSY",
                    "/v1/reason",
                )

        # Direct execution via NullReasoner / provider
        response = self._provider.reason(request, clock=clock)

        # Build response envelope
        claims_data = [
            {
                "level": c.level.value,
                "confidence": c.confidence,
                "statement": c.statement,
                "evidence_ids": list(c.evidence_ids),
            }
            for c in response.claims
        ]
        conclusion_data = None
        if response.conclusion:
            conclusion_data = {
                "level": response.conclusion.level.value,
                "confidence": response.conclusion.confidence,
                "statement": response.conclusion.statement,
                "evidence_ids": list(response.conclusion.evidence_ids),
            }

        data = {
            "request_id": req_id,
            "provider_id": response.provider_id,
            "provider_version": response.provider_version,
            "model_status": response.model_status.value,
            "evidence_state": response.evidence_state.value,
            "claims": claims_data,
            "conclusion": conclusion_data,
            "missing_evidence": list(response.missing_evidence),
            "recommended_investigations": list(response.recommended_investigations),

            "integrity": {
                "dropped_unknown_evidence_id": response.integrity.dropped_unknown_evidence_id,
                "dropped_no_surviving_reference": response.integrity.dropped_no_surviving_reference,
                "dropped_language_violation": response.integrity.dropped_language_violation,
                "downgraded_no_reference": response.integrity.downgraded_no_reference,
                "downgraded_causal_unsupported": response.integrity.downgraded_causal_unsupported,
                "downgraded_by_policy": response.integrity.downgraded_by_policy,
                "truncated_strings": response.integrity.truncated_strings,
                "retry_used": response.integrity.retry_used,
                "cap_ids": list(response.integrity.cap_ids),
            },
        }

        # Also persist outcome row if writer/storage_engine or conn is available
        try:
            outcome_id = f"out-{req_id}"
            from cortex_v1.reasoning.claims import GroundedResponse
            grounded = GroundedResponse(
                evidence_state=response.evidence_state,
                claims=response.claims,
                conclusion=response.conclusion,
                missing_evidence=response.missing_evidence,
                recommended_investigations=response.recommended_investigations,
                integrity=response.integrity,
            )
            unit_req = self._repo.store_request(request, status="COMPLETED", now_utc=now_utc)
            unit_out = self._repo.store_outcome(
                outcome_id,
                req_id,
                status=response.model_status,
                provider_id=response.provider_id,
                provider_version=response.provider_version,
                model_name=None,
                model_digest=None,
                grounded=grounded,
                raw_model_response=None,
                elapsed_ms=0,
                now_utc=now_utc,
            )
            if self._storage_engine is not None and hasattr(self._storage_engine, "submit"):
                self._storage_engine.submit(unit_req)
                self._storage_engine.submit(unit_out)
            elif conn is not None and hasattr(conn, "execute"):
                for stmt in unit_req.statements:
                    conn.execute(stmt.sql, stmt.params)
                for stmt in unit_out.statements:
                    conn.execute(stmt.sql, stmt.params)
                if hasattr(conn, "commit"):
                    conn.commit()
        except Exception:
            pass

        return api_success_response(data, now_utc=now_utc)

