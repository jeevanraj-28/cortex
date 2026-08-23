-- Cortex Storage Schema v1 Migration 0002: Observation Rollups
-- Stores aggregated rollup metrics per observer bucket

CREATE TABLE IF NOT EXISTS observation_rollups (
    bucket_start_utc TEXT NOT NULL,
    bucket_seconds INTEGER NOT NULL,
    observer_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    sample_count INTEGER NOT NULL,
    available_count INTEGER NOT NULL,
    min REAL,
    max REAL,
    sum REAL,
    created_at_utc TEXT NOT NULL,
    PRIMARY KEY(bucket_start_utc, bucket_seconds, observer_id, metric_name)
);

CREATE INDEX IF NOT EXISTS idx_rollups_observer_metric ON observation_rollups(observer_id, metric_name, bucket_start_utc);
