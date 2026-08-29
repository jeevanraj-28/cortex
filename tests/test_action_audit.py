"""Tests for tamper-evident hash-chained action audit (§F.12.3, §F.15.3, P5.14)."""
from __future__ import annotations

from pathlib import Path

import pytest

from cortex_v1.actions.audit import (
    GENESIS_HASH,
    ActionAuditEntry,
    calculate_entry_hash,
    verify_audit_chain,
)


@pytest.mark.reasoning
def test_audit_genesis_hash_is_64_zeros() -> None:
    """GENESIS_HASH constant is 64 zero characters."""
    assert GENESIS_HASH == "0" * 64
    assert len(GENESIS_HASH) == 64


@pytest.mark.reasoning
def test_audit_chain_verification_passes_on_valid_sequence() -> None:
    """Valid hash chain verifies with None (no tampering)."""
    e1_data = {"kind": "PROPOSAL", "proposal_id": "prop-1"}
    h1 = calculate_entry_hash(GENESIS_HASH, e1_data)
    entry1 = ActionAuditEntry(
        sequence=1,
        recorded_at_utc="2026-08-29T07:00:00.000000Z",
        entry_kind="PROPOSAL",
        proposal_id="prop-1",
        approval_id=None,
        execution_id=None,
        decision=None,
        reason=None,
        entry_data=e1_data,
        prev_hash=GENESIS_HASH,
        entry_hash=h1,
    )

    e2_data = {"kind": "APPROVAL", "proposal_id": "prop-1", "approval_id": "appr-1"}
    h2 = calculate_entry_hash(h1, e2_data)
    entry2 = ActionAuditEntry(
        sequence=2,
        recorded_at_utc="2026-08-29T07:01:00.000000Z",
        entry_kind="APPROVAL",
        proposal_id="prop-1",
        approval_id="appr-1",
        execution_id=None,
        decision=None,
        reason=None,
        entry_data=e2_data,
        prev_hash=h1,
        entry_hash=h2,
    )

    mismatch = verify_audit_chain((entry1, entry2))
    assert mismatch is None


@pytest.mark.reasoning
def test_audit_chain_verification_detects_tampered_entry() -> None:
    """Mutating one byte in entry 2 causes verify_audit_chain to return sequence 2."""
    e1_data = {"kind": "PROPOSAL", "proposal_id": "prop-1"}
    h1 = calculate_entry_hash(GENESIS_HASH, e1_data)
    entry1 = ActionAuditEntry(
        sequence=1,
        recorded_at_utc="2026-08-29T07:00:00.000000Z",
        entry_kind="PROPOSAL",
        proposal_id="prop-1",
        approval_id=None,
        execution_id=None,
        decision=None,
        reason=None,
        entry_data=e1_data,
        prev_hash=GENESIS_HASH,
        entry_hash=h1,
    )

    e2_data = {"kind": "APPROVAL", "proposal_id": "prop-1", "approval_id": "appr-1"}
    h2 = calculate_entry_hash(h1, e2_data)
    # Tampered entry 2
    tampered_e2_data = {"kind": "APPROVAL", "proposal_id": "prop-1", "approval_id": "tampered-appr"}
    entry2_tampered = ActionAuditEntry(
        sequence=2,
        recorded_at_utc="2026-08-29T07:01:00.000000Z",
        entry_kind="APPROVAL",
        proposal_id="prop-1",
        approval_id="tampered-appr",
        execution_id=None,
        decision=None,
        reason=None,
        entry_data=tampered_e2_data,
        prev_hash=h1,
        entry_hash=h2,
    )

    mismatch = verify_audit_chain((entry1, entry2_tampered))
    assert mismatch == 2


@pytest.mark.reasoning
def test_action_repository_contains_no_update_or_delete_on_action_audit() -> None:
    """action_repository module contains no UPDATE or DELETE SQL statements on action_audit (§F.15.3)."""
    repo_file = (
        Path(__file__).parent.parent
        / "src"
        / "cortex_v1"
        / "core"
        / "storage"
        / "repositories"
        / "action_repository.py"
    )
    assert repo_file.exists()
    content = repo_file.read_text(encoding="utf-8").upper()

    assert "UPDATE ACTION_AUDIT" not in content
    assert "DELETE FROM ACTION_AUDIT" not in content
    assert "DELETE ACTION_AUDIT" not in content
