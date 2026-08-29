"""Action repository for SQLite persistence (§F.12, §F.15.3).

TRUST: Fully trusted repository enforcing parameterized queries and append-only audit trail.
No UPDATE or DELETE statements are defined for action_audit.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from cortex_v1.actions.approval import Approval
from cortex_v1.actions.audit import GENESIS_HASH, ActionAuditEntry
from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
)
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier

__all__ = [
    "ActionExecutionRecord",
    "ActionRepository",
]


@dataclass(frozen=True, slots=True)
class ActionExecutionRecord:
    """Stored action execution domain record (§F.15.3)."""

    execution_id: str
    proposal_id: str
    approval_id: str
    started_at_utc: str
    finished_at_utc: str
    outcome: str
    failure_kind: str | None
    failure_detail_template_id: str | None
    detail: str
    output_path: str | None


class ActionRepository:
    """Repository managing action_proposals, action_approvals, action_executions, and action_audit."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection

    def insert_proposal(self, proposal: ActionProposal, fingerprint: str) -> None:
        """Insert or replace an action proposal record."""
        stmt = """
        INSERT OR REPLACE INTO action_proposals (
            proposal_id,
            created_at_utc,
            action_type,
            origin,
            risk_tier,
            reversibility,
            actor,
            target_json,
            payload_json,
            evidence_ids_json,
            evidence_band,
            fingerprint,
            dry_run_completed
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        self._conn.execute(
            stmt,
            (
                proposal.proposal_id,
                proposal.created_at_utc,
                proposal.action_type.value,
                proposal.origin.value,
                proposal.risk_tier.value,
                proposal.reversibility.value,
                proposal.actor,
                canonical_json(proposal.target),
                canonical_json(proposal.payload),
                canonical_json(list(proposal.evidence_ids)),
                proposal.evidence_band.value,
                fingerprint,
                1 if proposal.dry_run_completed else 0,
            ),
        )
        self._conn.commit()

    def get_proposal(self, proposal_id: str) -> ActionProposal | None:
        """Fetch an ActionProposal by proposal_id."""
        stmt = """
        SELECT
            proposal_id,
            created_at_utc,
            action_type,
            origin,
            risk_tier,
            reversibility,
            actor,
            target_json,
            payload_json,
            evidence_ids_json,
            evidence_band,
            dry_run_completed
        FROM action_proposals
        WHERE proposal_id = ?;
        """
        cursor = self._conn.execute(stmt, (proposal_id,))
        row = cursor.fetchone()
        if not row:
            return None

        return ActionProposal(
            proposal_id=row[0],
            created_at_utc=row[1],
            action_type=ActionType(row[2]),
            origin=ActionOrigin(row[3]),
            risk_tier=RiskTier(row[4]),
            reversibility=Reversibility(row[5]),
            actor=row[6],
            target=json.loads(row[7]),
            payload=json.loads(row[8]),
            evidence_ids=tuple(json.loads(row[9])),
            evidence_band=ConfidenceBand(row[10]),
            dry_run_completed=bool(row[11]),
        )

    def list_proposals(self, limit: int = 50) -> tuple[ActionProposal, ...]:
        """List recent action proposals ordered by creation time descending."""
        stmt = """
        SELECT
            proposal_id,
            created_at_utc,
            action_type,
            origin,
            risk_tier,
            reversibility,
            actor,
            target_json,
            payload_json,
            evidence_ids_json,
            evidence_band,
            dry_run_completed
        FROM action_proposals
        ORDER BY created_at_utc DESC, proposal_id DESC
        LIMIT ?;
        """
        cursor = self._conn.execute(stmt, (max(1, limit),))
        results: list[ActionProposal] = []
        for row in cursor.fetchall():
            results.append(
                ActionProposal(
                    proposal_id=row[0],
                    created_at_utc=row[1],
                    action_type=ActionType(row[2]),
                    origin=ActionOrigin(row[3]),
                    risk_tier=RiskTier(row[4]),
                    reversibility=Reversibility(row[5]),
                    actor=row[6],
                    target=json.loads(row[7]),
                    payload=json.loads(row[8]),
                    evidence_ids=tuple(json.loads(row[9])),
                    evidence_band=ConfidenceBand(row[10]),
                    dry_run_completed=bool(row[11]),
                )
            )
        return tuple(results)

    def insert_approval(self, approval: Approval) -> None:
        """Insert or replace an action approval record."""
        stmt = """
        INSERT OR REPLACE INTO action_approvals (
            approval_id,
            proposal_id,
            fingerprint,
            approver_identity,
            token,
            issued_at_utc,
            expires_at_utc,
            consumed_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """
        self._conn.execute(
            stmt,
            (
                approval.approval_id,
                approval.proposal_id,
                approval.fingerprint,
                approval.approver_identity,
                approval.token,
                approval.issued_at_utc,
                approval.expires_at_utc,
                approval.consumed_at_utc,
            ),
        )
        self._conn.commit()

    def get_approval(self, approval_id: str) -> Approval | None:
        """Fetch approval by approval_id."""
        stmt = """
        SELECT
            approval_id,
            proposal_id,
            fingerprint,
            approver_identity,
            token,
            issued_at_utc,
            expires_at_utc,
            consumed_at_utc
        FROM action_approvals
        WHERE approval_id = ?;
        """
        cursor = self._conn.execute(stmt, (approval_id,))
        row = cursor.fetchone()
        if not row:
            return None

        return Approval(
            approval_id=row[0],
            proposal_id=row[1],
            fingerprint=row[2],
            approver_identity=row[3],
            token=row[4],
            issued_at_utc=row[5],
            expires_at_utc=row[6],
            consumed_at_utc=row[7],
        )

    def get_approval_by_token(self, token: str) -> Approval | None:
        """Fetch approval by single-use token."""
        stmt = """
        SELECT
            approval_id,
            proposal_id,
            fingerprint,
            approver_identity,
            token,
            issued_at_utc,
            expires_at_utc,
            consumed_at_utc
        FROM action_approvals
        WHERE token = ?;
        """
        cursor = self._conn.execute(stmt, (token,))
        row = cursor.fetchone()
        if not row:
            return None

        return Approval(
            approval_id=row[0],
            proposal_id=row[1],
            fingerprint=row[2],
            approver_identity=row[3],
            token=row[4],
            issued_at_utc=row[5],
            expires_at_utc=row[6],
            consumed_at_utc=row[7],
        )

    def consume_approval_and_record_execution(
        self,
        *,
        approval_id: str,
        consumed_at_utc: str,
        execution: ActionExecutionRecord,
    ) -> None:
        """Consume an approval token and record action execution atomically in a single transaction."""
        update_stmt = """
        UPDATE action_approvals
        SET consumed_at_utc = ?
        WHERE approval_id = ? AND consumed_at_utc IS NULL;
        """
        insert_stmt = """
        INSERT INTO action_executions (
            execution_id,
            proposal_id,
            approval_id,
            started_at_utc,
            finished_at_utc,
            outcome,
            failure_kind,
            failure_detail_template_id,
            detail,
            output_path
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        cursor = self._conn.cursor()
        cursor.execute(update_stmt, (consumed_at_utc, approval_id))
        cursor.execute(
            insert_stmt,
            (
                execution.execution_id,
                execution.proposal_id,
                execution.approval_id,
                execution.started_at_utc,
                execution.finished_at_utc,
                execution.outcome,
                execution.failure_kind,
                execution.failure_detail_template_id,
                execution.detail,
                execution.output_path,
            ),
        )
        self._conn.commit()

    def get_execution(self, execution_id: str) -> ActionExecutionRecord | None:
        """Fetch execution record by execution_id."""
        stmt = """
        SELECT
            execution_id,
            proposal_id,
            approval_id,
            started_at_utc,
            finished_at_utc,
            outcome,
            failure_kind,
            failure_detail_template_id,
            detail,
            output_path
        FROM action_executions
        WHERE execution_id = ?;
        """
        cursor = self._conn.execute(stmt, (execution_id,))
        row = cursor.fetchone()
        if not row:
            return None

        return ActionExecutionRecord(
            execution_id=row[0],
            proposal_id=row[1],
            approval_id=row[2],
            started_at_utc=row[3],
            finished_at_utc=row[4],
            outcome=row[5],
            failure_kind=row[6],
            failure_detail_template_id=row[7],
            detail=row[8],
            output_path=row[9],
        )

    def append_audit_entry(self, entry: ActionAuditEntry) -> None:
        """Append an entry to the tamper-evident hash-chained audit trail."""
        stmt = """
        INSERT INTO action_audit (
            recorded_at_utc,
            entry_kind,
            proposal_id,
            approval_id,
            execution_id,
            decision,
            reason,
            entry_json,
            prev_hash,
            entry_hash
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        self._conn.execute(
            stmt,
            (
                entry.recorded_at_utc,
                entry.entry_kind,
                entry.proposal_id,
                entry.approval_id,
                entry.execution_id,
                entry.decision,
                entry.reason,
                canonical_json(entry.entry_data),
                entry.prev_hash,
                entry.entry_hash,
            ),
        )
        self._conn.commit()

    def get_audit_entries(
        self,
        proposal_id: str | None = None,
        limit: int = 100,
    ) -> tuple[ActionAuditEntry, ...]:
        """Fetch audit trail in strict sequence order."""
        if proposal_id:
            stmt = """
            SELECT
                sequence,
                recorded_at_utc,
                entry_kind,
                proposal_id,
                approval_id,
                execution_id,
                decision,
                reason,
                entry_json,
                prev_hash,
                entry_hash
            FROM action_audit
            WHERE proposal_id = ?
            ORDER BY sequence ASC
            LIMIT ?;
            """
            cursor = self._conn.execute(stmt, (proposal_id, max(1, limit)))
        else:
            stmt = """
            SELECT
                sequence,
                recorded_at_utc,
                entry_kind,
                proposal_id,
                approval_id,
                execution_id,
                decision,
                reason,
                entry_json,
                prev_hash,
                entry_hash
            FROM action_audit
            ORDER BY sequence ASC
            LIMIT ?;
            """
            cursor = self._conn.execute(stmt, (max(1, limit),))

        results: list[ActionAuditEntry] = []
        for row in cursor.fetchall():
            results.append(
                ActionAuditEntry(
                    sequence=row[0],
                    recorded_at_utc=row[1],
                    entry_kind=row[2],
                    proposal_id=row[3],
                    approval_id=row[4],
                    execution_id=row[5],
                    decision=row[6],
                    reason=row[7],
                    entry_data=json.loads(row[8]),
                    prev_hash=row[9],
                    entry_hash=row[10],
                )
            )
        return tuple(results)

    def get_latest_audit_hash(self) -> str:
        """Fetch the entry_hash of the latest audit entry, or GENESIS_HASH if empty."""
        stmt = "SELECT entry_hash FROM action_audit ORDER BY sequence DESC LIMIT 1;"
        cursor = self._conn.execute(stmt)
        row = cursor.fetchone()
        if not row:
            return GENESIS_HASH
        return str(row[0])
