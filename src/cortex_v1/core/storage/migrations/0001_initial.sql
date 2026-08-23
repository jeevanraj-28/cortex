CREATE TABLE schema_migrations (
    version     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    applied_at  TEXT NOT NULL,
    checksum    TEXT NOT NULL
);

CREATE TABLE capabilities (
    capability_id      TEXT PRIMARY KEY,
    status             TEXT NOT NULL,
    mechanism          TEXT,
    requires_elevation INTEGER NOT NULL,
    probed_at_utc      TEXT NOT NULL,
    detail             TEXT
);

CREATE TABLE observations (
    observation_id    TEXT PRIMARY KEY,
    observer_id       TEXT NOT NULL,
    observer_version  TEXT NOT NULL,
    sequence          INTEGER NOT NULL,
    observed_at_utc   TEXT NOT NULL,
    monotonic_ts      REAL NOT NULL,
    duration_seconds  REAL,
    status            TEXT NOT NULL,
    mechanism         TEXT NOT NULL,
    capability_status TEXT NOT NULL,
    completeness      TEXT,
    error_code        TEXT,
    retention_class   TEXT NOT NULL,
    payload_json      TEXT
);
CREATE INDEX idx_observations_observed ON observations(observed_at_utc, observation_id);
CREATE INDEX idx_observations_observer ON observations(observer_id, observed_at_utc, observation_id);

CREATE TABLE episodes (
    episode_id             TEXT PRIMARY KEY,
    episode_version        INTEGER NOT NULL,
    correlation_key        TEXT NOT NULL,
    state                  TEXT NOT NULL,
    opened_at_utc          TEXT NOT NULL,
    last_activity_at_utc   TEXT NOT NULL,
    closed_at_utc          TEXT,
    close_reason           TEXT,
    merged_into_episode_id TEXT REFERENCES episodes(episode_id) ON DELETE SET NULL,
    continues_from_episode_id TEXT REFERENCES episodes(episode_id) ON DELETE SET NULL,
    primary_actor_kind     TEXT,
    primary_actor_identity TEXT,
    completeness           TEXT NOT NULL,
    confidence             TEXT NOT NULL,
    event_count            INTEGER NOT NULL,
    detection_count        INTEGER NOT NULL,
    event_ids_truncated    INTEGER NOT NULL,
    summary                TEXT NOT NULL,
    observed_effects_json  TEXT NOT NULL,
    missing_evidence_json  TEXT NOT NULL,
    contrary_evidence_json TEXT NOT NULL,
    ingested_at_utc        TEXT NOT NULL,
    updated_at_utc         TEXT NOT NULL
);
CREATE INDEX idx_episodes_opened   ON episodes(opened_at_utc, episode_id);
CREATE INDEX idx_episodes_state    ON episodes(state, last_activity_at_utc, episode_id);
CREATE INDEX idx_episodes_corrkey  ON episodes(correlation_key, opened_at_utc, episode_id);

CREATE TABLE episode_actors (
    episode_id     TEXT NOT NULL REFERENCES episodes(episode_id) ON DELETE CASCADE,
    actor_kind     TEXT NOT NULL,
    actor_identity TEXT NOT NULL,
    display_name   TEXT,
    first_seen_utc TEXT NOT NULL,
    last_seen_utc  TEXT NOT NULL,
    PRIMARY KEY (episode_id, actor_identity)
);
CREATE INDEX idx_episode_actors_identity ON episode_actors(actor_identity, episode_id);

CREATE TABLE events (
    event_id                  TEXT PRIMARY KEY,
    event_type                TEXT NOT NULL,
    schema_version            INTEGER NOT NULL,
    lane                      TEXT NOT NULL,
    occurred_at_utc           TEXT NOT NULL,
    observed_at_utc           TEXT NOT NULL,
    monotonic_ts              REAL NOT NULL,
    actor_kind                TEXT,
    actor_identity            TEXT,
    actor_display_name        TEXT,
    resource_kind             TEXT,
    resource_identity         TEXT,
    resource_display_name     TEXT,
    completeness              TEXT NOT NULL,
    source_status             TEXT NOT NULL,
    sampling_interval_seconds REAL,
    quality_notes_json        TEXT NOT NULL,
    coalesced_count           INTEGER NOT NULL,
    payload_json              TEXT NOT NULL,
    payload_fingerprint       TEXT NOT NULL,
    episode_id                TEXT REFERENCES episodes(episode_id) ON DELETE SET NULL,
    ingested_at_utc           TEXT NOT NULL
);
CREATE INDEX idx_events_occurred       ON events(occurred_at_utc, event_id);
CREATE INDEX idx_events_type_occurred  ON events(event_type, occurred_at_utc, event_id);
CREATE INDEX idx_events_actor_occurred ON events(actor_identity, occurred_at_utc, event_id);
CREATE INDEX idx_events_episode        ON events(episode_id, occurred_at_utc, event_id);

CREATE TABLE event_observation_links (
    event_id       TEXT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
    observation_id TEXT NOT NULL,
    position       INTEGER NOT NULL,
    PRIMARY KEY (event_id, observation_id)
);
CREATE INDEX idx_event_obs_links_observation ON event_observation_links(observation_id, event_id);

CREATE TABLE detections (
    detection_id       TEXT PRIMARY KEY,
    rule_id            TEXT NOT NULL,
    rule_version       TEXT NOT NULL,
    scope_key          TEXT NOT NULL,
    detected_at_utc    TEXT NOT NULL,
    window_start_utc   TEXT NOT NULL,
    window_end_utc     TEXT NOT NULL,
    severity           TEXT NOT NULL,
    confidence         TEXT NOT NULL,
    summary            TEXT NOT NULL,
    evidence_truncated INTEGER NOT NULL,
    limitations_json   TEXT NOT NULL,
    recurrence_count   INTEGER NOT NULL,
    first_seen_utc     TEXT NOT NULL,
    last_seen_utc      TEXT NOT NULL,
    episode_id         TEXT REFERENCES episodes(episode_id) ON DELETE SET NULL,
    ingested_at_utc    TEXT NOT NULL
);
CREATE INDEX idx_detections_detected      ON detections(detected_at_utc, detection_id);
CREATE INDEX idx_detections_rule_detected ON detections(rule_id, detected_at_utc, detection_id);
CREATE INDEX idx_detections_scope         ON detections(scope_key, detected_at_utc, detection_id);
CREATE INDEX idx_detections_episode       ON detections(episode_id, detected_at_utc, detection_id);

CREATE TABLE evidence_links (
    detection_id TEXT NOT NULL REFERENCES detections(detection_id) ON DELETE CASCADE,
    kind         TEXT NOT NULL,
    identifier   TEXT NOT NULL,
    position     INTEGER NOT NULL,
    PRIMARY KEY (detection_id, kind, identifier)
);
CREATE INDEX idx_evidence_links_identifier ON evidence_links(identifier, detection_id);

CREATE TABLE health_metrics (
    recorded_at_utc TEXT NOT NULL,
    metric_key      TEXT NOT NULL,
    metric_value    REAL,
    metric_text     TEXT,
    PRIMARY KEY (recorded_at_utc, metric_key)
);
CREATE INDEX idx_health_key_time ON health_metrics(metric_key, recorded_at_utc);
