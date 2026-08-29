"""Tamper-evident append-only hash-chained action audit (§F.12.3).

TRUST: Cryptographically linked audit records verifying the integrity of proposals, approvals, denials, and executions.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Sequence

from cortex_v1.core.events.serialization import canonical_json

__all__ = [
    "GENESIS_HASH",
    "ActionAuditEntry",
    "calculate_entry_hash",
    "verify_audit_chain",
]

GENESIS_HASH: str = "0" * 64


@dataclass(frozen=True, slots=True)
class ActionAuditEntry:
    """Immutable audit record within the tamper-evident hash chain (§F.12.3)."""

    sequence: int
    recorded_at_utc: str
    entry_kind: str
    proposal_id: str | None
    approval_id: str | None
    execution_id: str | None
    decision: str | None
    reason: str | None
    entry_data: dict[str, Any]
    prev_hash: str
    entry_hash: str


def calculate_entry_hash(prev_hash: str, entry_data: dict[str, Any]) -> str:
    """Calculate deterministic SHA-256 entry hash linking to previous block hash."""
    payload_str = prev_hash + canonical_json(entry_data)
    return hashlib.sha256(payload_str.encode("utf-8")).hexdigest()


def verify_audit_chain(entries: Sequence[ActionAuditEntry]) -> int | None:
    """Verify integrity of the audit hash chain.

    Returns:
        None if the entire chain is cryptographically intact and unbroken.
        sequence_number (int) of the first detected tampering or broken link.
    """
    expected_prev = GENESIS_HASH

    for idx, entry in enumerate(entries, start=1):
        if entry.sequence != idx:
            return entry.sequence

        if entry.prev_hash != expected_prev:
            return entry.sequence

        computed_hash = calculate_entry_hash(entry.prev_hash, entry.entry_data)
        if computed_hash != entry.entry_hash:
            return entry.sequence

        expected_prev = entry.entry_hash

    return None
