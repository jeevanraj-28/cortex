"""Tests for ActionRepository and Migration 0005 (§F.12, §F.15.3, P5.14)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from cortex_v1.actions.approval import Approval, proposal_fingerprint
from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
)
from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.repositories.action_repository import (
    ActionExecutionRecord,
    ActionRepository,
)
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier


@pytest.fixture
def db_conn(tmp_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(tmp_path / "test_actions.db")
    migrator = Migrator()
    migrator.apply(conn, FrozenClock())
    return conn


@pytest.mark.storage
def test_migration_0005_creates_action_tables(db_conn: sqlite3.Connection) -> None:
    """Migration 0005 creates action_proposals, action_approvals, action_executions, action_audit."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = {row[0] for row in cursor.fetchall()}

    assert "action_proposals" in tables
    assert "action_approvals" in tables
    assert "action_executions" in tables
    assert "action_audit" in tables


@pytest.mark.storage
def test_action_repo_proposal_and_approval_roundtrip(db_conn: sqlite3.Connection) -> None:
    """ActionRepository inserts and retrieves proposals and approvals."""
    repo = ActionRepository(db_conn)
    proposal = ActionProposal(
        proposal_id="prop-001",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "notif-001"},
        payload={"message": "System status nominal"},
        evidence_ids=("ev-001", "ev-002"),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    fp = proposal_fingerprint(proposal)
    repo.insert_proposal(proposal, fingerprint=fp)

    retrieved_prop = repo.get_proposal("prop-001")
    assert retrieved_prop is not None
    assert retrieved_prop.proposal_id == "prop-001"
    assert retrieved_prop.actor == "local_operator"
    assert retrieved_prop.evidence_ids == ("ev-001", "ev-002")

    approval = Approval(
        approval_id="appr-001",
        proposal_id="prop-001",
        fingerprint=fp,
        approver_identity="local_operator",
        token="token-abc-123",
        issued_at_utc="2026-08-29T07:01:00.000000Z",
        expires_at_utc="2026-08-29T07:06:00.000000Z",
        consumed_at_utc=None,
    )
    repo.insert_approval(approval)

    retrieved_appr = repo.get_approval("appr-001")
    assert retrieved_appr is not None
    assert retrieved_appr.approval_id == "appr-001"
    assert retrieved_appr.token == "token-abc-123"

    by_token = repo.get_approval_by_token("token-abc-123")
    assert by_token is not None
    assert by_token.approval_id == "appr-001"


@pytest.mark.storage
def test_action_repo_consume_approval_and_record_execution(db_conn: sqlite3.Connection) -> None:
    """Single-transaction execution recording and approval consumption."""
    repo = ActionRepository(db_conn)
    proposal = ActionProposal(
        proposal_id="prop-002",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "notif-002"},
        payload={"message": "Execute test"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    fp = proposal_fingerprint(proposal)
    repo.insert_proposal(proposal, fingerprint=fp)

    approval = Approval(
        approval_id="appr-002",
        proposal_id="prop-002",
        fingerprint=fp,
        approver_identity="local_operator",
        token="token-xyz-789",
        issued_at_utc="2026-08-29T07:01:00.000000Z",
        expires_at_utc="2026-08-29T07:06:00.000000Z",
        consumed_at_utc=None,
    )
    repo.insert_approval(approval)

    exec_record = ActionExecutionRecord(
        execution_id="exec-001",
        proposal_id="prop-002",
        approval_id="appr-002",
        started_at_utc="2026-08-29T07:02:00.000000Z",
        finished_at_utc="2026-08-29T07:02:01.000000Z",
        outcome="SUCCESS",
        failure_kind=None,
        failure_detail_template_id=None,
        detail="Notification delivered successfully.",
        output_path=None,
    )
    repo.consume_approval_and_record_execution(
        approval_id="appr-002",
        consumed_at_utc="2026-08-29T07:02:01.000000Z",
        execution=exec_record,
    )

    # Verify approval is now consumed
    appr_after = repo.get_approval("appr-002")
    assert appr_after is not None
    assert appr_after.consumed_at_utc == "2026-08-29T07:02:01.000000Z"

    # Verify execution record
    exec_after = repo.get_execution("exec-001")
    assert exec_after is not None
    assert exec_after.outcome == "SUCCESS"
