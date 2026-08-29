"""HTTP API handlers for Action endpoints (§F.13.4, §F.14, ADR-033, P5.15).

TRUST: Enforces authentication, local confirmation bounds, RFC-7807 error envelopes,
and 5-check pre-execution revalidation.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import datetime
from typing import Any

from cortex_v1.actions.approval import (
    issue_approval,
    proposal_fingerprint,
)
from cortex_v1.actions.audit import (
    ActionAuditEntry,
    calculate_entry_hash,
    verify_audit_chain,
)
from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
    LiveStateSnapshot,
)
from cortex_v1.actions.executor import ActionExecutor
from cortex_v1.actions.policy import evaluate_policy
from cortex_v1.actions.registry import ActionRegistry
from cortex_v1.api.envelope import api_success_response
from cortex_v1.api.errors import problem_response
from cortex_v1.core.clock import Clock, SystemClock
from cortex_v1.core.configuration import ActionsConfig
from cortex_v1.core.storage.repositories.action_repository import (
    ActionExecutionRecord,
    ActionRepository,
)
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier

__all__ = ["ActionHandlers", "DefaultLiveState"]


class DefaultLiveState(LiveStateSnapshot):
    """Default runtime live state implementation."""

    def privilege_ok_for(self, action_type: ActionType) -> bool:
        return True

    def in_cooldown(self, action_type: ActionType, target_key: str, now_utc: datetime) -> bool:
        return False

    def rate_budget_remaining(self, action_type: ActionType, now_utc: datetime) -> int:
        return 10

    def target_resolves(self, target: dict[str, Any]) -> bool:
        return True


class ActionHandlers:
    """HTTP API handlers for actions subsystem."""

    def __init__(
        self,
        *,
        repository: ActionRepository,
        config: ActionsConfig,
        local_secret: str = "default-local-secret",
        live_state: LiveStateSnapshot | None = None,
        clock: Clock | None = None,
        registry: ActionRegistry | None = None,
    ) -> None:
        self._repo = repository
        self._config = config
        self._local_secret = local_secret
        self._live_state = live_state or DefaultLiveState()
        self._clock = clock or SystemClock()
        self._registry = registry or ActionRegistry()
        self._executor = ActionExecutor(config=self._config, registry=self._registry)

    def handle_preview(
        self,
        body_bytes: bytes,
        headers: dict[str, str],
        now_utc: datetime | None = None,
    ) -> tuple[int, str, bytes]:
        """POST /v1/actions/preview — preview proposal and evaluate policy."""
        now = now_utc or self._clock.now_utc()
        try:
            body = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except (ValueError, UnicodeDecodeError):
            return problem_response(
                status=400,
                code="bad_request",
                title="Bad Request",
                template_id="E_BAD_REQUEST",
                instance="/v1/actions/preview",
            )

        now_str = format_utc(now)
        try:
            proposal = ActionProposal(
                proposal_id=body.get("proposal_id", f"prop_{uuid.uuid4().hex[:12]}"),
                created_at_utc=now_str,
                action_type=ActionType(body["action_type"]),
                origin=ActionOrigin.DETERMINISTIC_POLICY,
                risk_tier=RiskTier(body.get("risk_tier", "investigate")),
                reversibility=Reversibility(body.get("reversibility", "no_change")),
                actor=body.get("actor", "local_operator"),
                target=body.get("target", {}),
                payload=body.get("payload", {}),
                evidence_ids=tuple(body.get("evidence_ids", ())),
                evidence_band=ConfidenceBand(body.get("evidence_band", "high")),
                dry_run_completed=bool(body.get("dry_run_completed", False)),
            )
        except (KeyError, ValueError) as exc:
            return problem_response(
                status=400,
                code="invalid_proposal",
                title="Invalid Proposal",
                template_id="E_INVALID_PROPOSAL",
                instance="/v1/actions/preview",
                slots={"detail": str(exc)},
            )

        decision = evaluate_policy(
            proposal,
            config=self._config,
            live_state=self._live_state,
            now_utc=now,
            registry=self._registry,
        )

        resp_body = {
            "proposal": proposal.as_payload(),
            "decision": {
                "allowed": decision.allowed,
                "reason": decision.reason.value,
                "detail": decision.detail,
                "evaluated_at_utc": decision.evaluated_at_utc,
            },
        }
        return api_success_response(resp_body, now_utc=now)

    def handle_approve(
        self,
        proposal_id: str,
        headers: dict[str, str],
        now_utc: datetime | None = None,
    ) -> tuple[int, str, bytes]:
        """POST /v1/actions/{proposal_id}/approve — issue approval token."""
        now = now_utc or self._clock.now_utc()
        # ADR-033 Local confirmation enforcement
        if not self._config.allow_api_approval:
            return problem_response(
                status=403,
                code="approval_requires_local_confirmation",
                title="approval_requires_local_confirmation",
                template_id="E_LOCAL_CONFIRM_REQUIRED",
                instance=f"/v1/actions/{proposal_id}/approve",
                slots={"detail": "API approval is disabled. Use local CLI confirmation."},
            )

        proposal = self._repo.get_proposal(proposal_id)
        if proposal is None:
            return problem_response(
                status=404,
                code="not_found",
                title="Proposal Not Found",
                template_id="E_NOT_FOUND",
                instance=f"/v1/actions/{proposal_id}/approve",
            )

        # Validate local confirmation HMAC header
        confirm_hdr = headers.get("X-Cortex-Approval-Confirm") or headers.get("x-cortex-approval-confirm")
        if not confirm_hdr:
            return problem_response(
                status=403,
                code="approval_requires_local_confirmation",
                title="approval_requires_local_confirmation",
                template_id="E_LOCAL_CONFIRM_REQUIRED",
                instance=f"/v1/actions/{proposal_id}/approve",
            )

        fp = proposal_fingerprint(proposal)
        expected_hmac = hmac.new(
            self._local_secret.encode("utf-8"),
            fp.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(confirm_hdr, expected_hmac):
            return problem_response(
                status=403,
                code="approval_requires_local_confirmation",
                title="approval_requires_local_confirmation",
                template_id="E_LOCAL_CONFIRM_REQUIRED",
                instance=f"/v1/actions/{proposal_id}/approve",
            )

        approval = issue_approval(
            proposal,
            approver_identity="api_operator",
            ttl_seconds=self._config.approval_ttl_seconds,
            now_utc=now,
        )
        self._repo.insert_approval(approval)

        # Record in audit trail
        prev_hash = self._repo.get_latest_audit_hash()
        audit_data = {
            "kind": "APPROVAL",
            "proposal_id": proposal.proposal_id,
            "approval_id": approval.approval_id,
            "approver_identity": approval.approver_identity,
        }
        entry_hash = calculate_entry_hash(prev_hash, audit_data)
        audit_entry = ActionAuditEntry(
            sequence=0,
            recorded_at_utc=format_utc(now),
            entry_kind="APPROVAL",
            proposal_id=proposal.proposal_id,
            approval_id=approval.approval_id,
            execution_id=None,
            decision="APPROVED",
            reason=None,
            entry_data=audit_data,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        self._repo.append_audit_entry(audit_entry)

        return api_success_response(
            {
                "approval_id": approval.approval_id,
                "proposal_id": approval.proposal_id,
                "token": approval.token,
                "issued_at_utc": approval.issued_at_utc,
                "expires_at_utc": approval.expires_at_utc,
            },
            now_utc=now,
        )

    def handle_execute(
        self,
        proposal_id: str,
        body_bytes: bytes,
        headers: dict[str, str],
        now_utc: datetime | None = None,
    ) -> tuple[int, str, bytes]:
        """POST /v1/actions/{proposal_id}/execute — execute approved proposal."""
        now = now_utc or self._clock.now_utc()
        token = headers.get("X-Cortex-Approval-Token") or headers.get("x-cortex-approval-token")
        if not token and body_bytes:
            try:
                body = json.loads(body_bytes.decode("utf-8"))
                token = body.get("approval_token")
            except Exception:
                token = None

        if not token:
            return problem_response(
                status=409,
                code="approval_token_required",
                title="APPROVAL_NOT_FOUND",
                template_id="E_TOKEN_REQUIRED",
                instance=f"/v1/actions/{proposal_id}/execute",
            )

        proposal = self._repo.get_proposal(proposal_id)
        if proposal is None:
            return problem_response(
                status=404,
                code="not_found",
                title="Proposal Not Found",
                template_id="E_NOT_FOUND",
                instance=f"/v1/actions/{proposal_id}/execute",
            )

        approval = self._repo.get_approval_by_token(token)
        start_ts = format_utc(now)

        outcome = self._executor.execute_action(
            proposal=proposal,
            approval=approval,
            provided_token=token,
            live_state=self._live_state,
            now_utc=now,
        )

        fin_ts = format_utc(self._clock.now_utc())
        exec_id = f"exec_{uuid.uuid4().hex[:12]}"

        if not outcome.success:
            return problem_response(
                status=409,
                code=outcome.failure_kind or "execution_failed",
                title=outcome.failure_kind or "Execution Failed",
                template_id="E_EXECUTION_FAILED",
                instance=f"/v1/actions/{proposal_id}/execute",
                slots={"detail": outcome.detail},
            )

        # Record atomic execution and consume approval
        if approval is not None:
            exec_record = ActionExecutionRecord(
                execution_id=exec_id,
                proposal_id=proposal.proposal_id,
                approval_id=approval.approval_id,
                started_at_utc=start_ts,
                finished_at_utc=fin_ts,
                outcome="SUCCESS",
                failure_kind=None,
                failure_detail_template_id=None,
                detail=outcome.detail,
                output_path=outcome.output_path,
            )
            self._repo.consume_approval_and_record_execution(
                approval_id=approval.approval_id,
                consumed_at_utc=fin_ts,
                execution=exec_record,
            )

        return api_success_response(
            {
                "execution_id": exec_id,
                "proposal_id": proposal.proposal_id,
                "outcome": "SUCCESS",
                "detail": outcome.detail,
                "output_path": outcome.output_path,
            },
            now_utc=now,
        )

    def handle_list(
        self,
        query: dict[str, list[str]],
        now_utc: datetime | None = None,
    ) -> tuple[int, str, bytes]:
        """GET /v1/actions — list action proposals."""
        now = now_utc or self._clock.now_utc()
        limit = 50
        limit_val = query.get("limit", [None])[0]
        if limit_val is not None:
            try:
                limit = int(limit_val)
            except ValueError:
                limit = 50

        proposals = self._repo.list_proposals(limit=limit)
        items = [p.as_payload() for p in proposals]
        return api_success_response({"items": items, "count": len(items)}, now_utc=now)

    def handle_get(
        self,
        action_id: str,
        now_utc: datetime | None = None,
    ) -> tuple[int, str, bytes]:
        """GET /v1/actions/{id} — get proposal details and full audit trail."""
        now = now_utc or self._clock.now_utc()
        proposal = self._repo.get_proposal(action_id)
        if proposal is None:
            return problem_response(
                status=404,
                code="not_found",
                title="Not Found",
                template_id="E_NOT_FOUND",
                instance=f"/v1/actions/{action_id}",
            )

        audit_entries = self._repo.get_audit_entries(proposal_id=action_id)
        mismatch_seq = verify_audit_chain(audit_entries)

        audit_trail = [
            {
                "sequence": e.sequence,
                "recorded_at_utc": e.recorded_at_utc,
                "entry_kind": e.entry_kind,
                "decision": e.decision,
                "reason": e.reason,
                "entry_hash": e.entry_hash,
            }
            for e in audit_entries
        ]

        return api_success_response(
            {
                "proposal": proposal.as_payload(),
                "audit_trail": audit_trail,
                "audit_chain_verified": mismatch_seq is None,
                "tampered_sequence": mismatch_seq,
            },
            now_utc=now,
        )
