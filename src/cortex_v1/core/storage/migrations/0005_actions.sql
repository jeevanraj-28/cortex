-- Cortex Storage Schema v1 Migration 0005: Actions, Approvals, Executions, and Audit (§F.12, §F.15.3)
-- Stores action proposals, cryptographic approval tokens, execution outcomes, and tamper-evident append-only audit trail

CREATE TABLE IF NOT EXISTS action_proposals (
    proposal_id           TEXT PRIMARY KEY,
    created_at_utc        TEXT NOT NULL,
    action_type           TEXT NOT NULL,
    origin                TEXT NOT NULL,
    risk_tier             TEXT NOT NULL,
    reversibility         TEXT NOT NULL,
    actor                 TEXT NOT NULL,
    target_json           TEXT NOT NULL,
    payload_json          TEXT NOT NULL,
    evidence_ids_json     TEXT NOT NULL,
    evidence_band         TEXT NOT NULL,
    fingerprint           TEXT NOT NULL,
    dry_run_completed     INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_action_proposals_created
    ON action_proposals(created_at_utc, proposal_id);

CREATE TABLE IF NOT EXISTS action_approvals (
    approval_id           TEXT PRIMARY KEY,
    proposal_id           TEXT NOT NULL REFERENCES action_proposals(proposal_id),
    fingerprint           TEXT NOT NULL,
    approver_identity     TEXT NOT NULL,
    token                 TEXT NOT NULL UNIQUE,
    issued_at_utc         TEXT NOT NULL,
    expires_at_utc        TEXT NOT NULL,
    consumed_at_utc       TEXT
);

CREATE INDEX IF NOT EXISTS idx_action_approvals_proposal
    ON action_approvals(proposal_id, approval_id);

CREATE TABLE IF NOT EXISTS action_executions (
    execution_id               TEXT PRIMARY KEY,
    proposal_id                TEXT NOT NULL REFERENCES action_proposals(proposal_id),
    approval_id                TEXT NOT NULL REFERENCES action_approvals(approval_id),
    started_at_utc             TEXT NOT NULL,
    finished_at_utc            TEXT NOT NULL,
    outcome                    TEXT NOT NULL,
    failure_kind               TEXT,
    failure_detail_template_id TEXT,
    detail                     TEXT NOT NULL,
    output_path                TEXT
);

CREATE INDEX IF NOT EXISTS idx_action_executions_proposal
    ON action_executions(proposal_id, execution_id);

CREATE TABLE IF NOT EXISTS action_audit (
    sequence              INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at_utc       TEXT NOT NULL,
    entry_kind            TEXT NOT NULL,
    proposal_id           TEXT,
    approval_id           TEXT,
    execution_id          TEXT,
    decision              TEXT,
    reason                TEXT,
    entry_json            TEXT NOT NULL,
    prev_hash             TEXT NOT NULL,
    entry_hash            TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_action_audit_proposal
    ON action_audit(proposal_id, sequence);
