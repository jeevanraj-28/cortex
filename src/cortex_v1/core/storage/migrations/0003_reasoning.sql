-- Cortex Storage Schema v1 Migration 0003: Reasoning Requests and Outcomes (§F.11)
-- Stores asynchronous reasoning requests, provider outputs, grounded claims, and integrity accounting

CREATE TABLE IF NOT EXISTS reasoning_requests (
    request_id            TEXT PRIMARY KEY,
    question_kind         TEXT NOT NULL,
    window_start_utc      TEXT NOT NULL,
    window_end_utc        TEXT NOT NULL,
    package_fingerprint   TEXT NOT NULL,
    created_at_utc        TEXT NOT NULL,
    status                TEXT NOT NULL,
    error_detail          TEXT,
    request_json          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reasoning_requests_created ON reasoning_requests(created_at_utc, request_id);
CREATE INDEX IF NOT EXISTS idx_reasoning_requests_status ON reasoning_requests(status, created_at_utc);

CREATE TABLE IF NOT EXISTS reasoning_outcomes (
    outcome_id            TEXT PRIMARY KEY,
    request_id            TEXT NOT NULL REFERENCES reasoning_requests(request_id) ON DELETE CASCADE,
    status                TEXT NOT NULL,
    provider_id           TEXT NOT NULL,
    provider_version      TEXT NOT NULL,
    model_name            TEXT,
    model_digest          TEXT,
    evidence_state        TEXT NOT NULL,
    claims_count          INTEGER NOT NULL,
    has_conclusion        INTEGER NOT NULL,
    conclusion_level      TEXT,
    conclusion_confidence TEXT,
    dropped_unknown_ids   INTEGER NOT NULL,
    dropped_no_refs       INTEGER NOT NULL,
    dropped_language      INTEGER NOT NULL,
    downgraded_no_ref     INTEGER NOT NULL,
    downgraded_causal     INTEGER NOT NULL,
    downgraded_policy     INTEGER NOT NULL,
    truncated_strings     INTEGER NOT NULL,
    retry_used            INTEGER NOT NULL,
    cap_ids_json          TEXT NOT NULL,
    claims_json           TEXT NOT NULL,
    raw_model_response    TEXT,
    elapsed_ms            INTEGER NOT NULL,
    created_at_utc        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reasoning_outcomes_request ON reasoning_outcomes(request_id);
CREATE INDEX IF NOT EXISTS idx_reasoning_outcomes_created ON reasoning_outcomes(created_at_utc, outcome_id);
