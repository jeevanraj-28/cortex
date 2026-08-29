"""Cryptographic approval lifecycle and validation (§F.12).

TRUST: Approval tokens are payload-bound, single-use, expiring, and revalidated against live state.
"""
from __future__ import annotations

import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from cortex_v1.actions.contracts import (
    ActionProposal,
    LiveStateSnapshot,
)
from cortex_v1.actions.policy import evaluate_policy
from cortex_v1.core.configuration import ActionsConfig
from cortex_v1.core.events.ids import CORTEX_ID_NAMESPACE
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.timeformat import format_utc

__all__ = [
    "Approval",
    "issue_approval",
    "proposal_fingerprint",
    "validate_pre_execution",
]


def proposal_fingerprint(proposal: ActionProposal) -> str:
    """Compute deterministic SHA-256 fingerprint over canonical proposal payload."""
    payload_bytes = canonical_json(proposal.as_payload()).encode("utf-8")
    return hashlib.sha256(payload_bytes).hexdigest()


@dataclass(frozen=True, slots=True)
class Approval:
    """Cryptographic approval domain record (§F.12.1)."""

    approval_id: str
    proposal_id: str
    fingerprint: str
    approver_identity: str
    token: str
    issued_at_utc: str
    expires_at_utc: str
    consumed_at_utc: str | None = None


def issue_approval(
    proposal: ActionProposal,
    *,
    approver_identity: str,
    ttl_seconds: int = 300,
    now_utc: datetime,
) -> Approval:
    """Issue a cryptographic single-use approval token for an action proposal."""
    fp = proposal_fingerprint(proposal)
    issued_str = format_utc(now_utc)
    expires_str = format_utc(now_utc + timedelta(seconds=ttl_seconds))

    token_seed = f"{fp}:{approver_identity}:{issued_str}"
    token = str(uuid.uuid5(CORTEX_ID_NAMESPACE, token_seed))
    approval_id = f"appr_{token[:12]}"


    return Approval(
        approval_id=approval_id,
        proposal_id=proposal.proposal_id,
        fingerprint=fp,
        approver_identity=approver_identity,
        token=token,
        issued_at_utc=issued_str,
        expires_at_utc=expires_str,
        consumed_at_utc=None,
    )


def validate_pre_execution(
    proposal: ActionProposal,
    *,
    approval: Approval | None,
    provided_token: str,
    config: ActionsConfig,
    live_state: LiveStateSnapshot,
    now_utc: datetime,
) -> tuple[bool, str | None]:
    """Execute the five mandatory pre-execution checks in exact order (§F.12.2).

    Returns:
        (True, None) if all checks pass.
        (False, failure_reason) on any check failure.
    """
    now_str = format_utc(now_utc)

    # 1. Token exists and matches stored token
    if approval is None or not hmac.compare_digest(provided_token, approval.token):
        return False, "APPROVAL_NOT_FOUND"

    # 2. consumed_at_utc IS NULL
    if approval.consumed_at_utc is not None:
        return False, "APPROVAL_CONSUMED"

    # 3. now_utc < expires_at_utc
    if now_str >= approval.expires_at_utc:
        return False, "APPROVAL_EXPIRED"

    # 4. proposal_fingerprint(current_proposal) equals stored fingerprint
    current_fp = proposal_fingerprint(proposal)
    if not hmac.compare_digest(current_fp, approval.fingerprint):
        return False, "APPROVAL_FINGERPRINT_MISMATCH"

    # 5. Re-run evaluate_policy against live state and confirm target resolves
    decision = evaluate_policy(proposal, config=config, live_state=live_state, now_utc=now_utc)
    if not decision.allowed:
        return False, "AUTHORIZATION_VOID"

    return True, None
