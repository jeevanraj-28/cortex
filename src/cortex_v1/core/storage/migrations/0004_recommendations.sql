-- Cortex Storage Schema v1 Migration 0004: Closed Recommendations (§F.10, §F.15.2)
-- Stores deterministic recommendations with risk tier, template binding, and freshness tracking

CREATE TABLE IF NOT EXISTS recommendations (
    recommendation_row_id TEXT PRIMARY KEY,
    recommendation_id     TEXT NOT NULL,
    request_id            TEXT,
    created_at_utc        TEXT NOT NULL,
    package_fingerprint   TEXT NOT NULL,
    risk_tier             TEXT NOT NULL,
    reversibility         TEXT NOT NULL,
    template_id           TEXT NOT NULL,
    slots_json            TEXT NOT NULL,
    evidence_ids_json     TEXT NOT NULL,
    confidence_band       TEXT NOT NULL,
    stale_after_utc       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_recommendations_created_at
    ON recommendations(created_at_utc, recommendation_row_id);

CREATE INDEX IF NOT EXISTS idx_recommendations_risk_tier
    ON recommendations(risk_tier, created_at_utc, recommendation_row_id);
