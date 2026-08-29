"""Tests verifying that SQLite Schema v1 matches §F.2 table definitions, column types, and indexes."""
from __future__ import annotations

import pathlib
import sqlite3

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.storage.migrator import Migrator

EXPECTED_TABLES = frozenset([
    "schema_migrations",
    "capabilities",
    "observations",
    "observation_rollups",
    "episodes",
    "episode_actors",
    "events",
    "event_observation_links",
    "detections",
    "evidence_links",
    "health_metrics",
    "reasoning_requests",
    "reasoning_outcomes",
    "recommendations",
    "action_proposals",
    "action_approvals",
    "action_executions",
    "action_audit",
])

EXPECTED_INDEXES = frozenset([
    "idx_observations_observed",
    "idx_observations_observer",
    "idx_rollups_observer_metric",
    "idx_episodes_opened",
    "idx_episodes_state",
    "idx_episodes_corrkey",
    "idx_episode_actors_identity",
    "idx_events_occurred",
    "idx_events_type_occurred",
    "idx_events_actor_occurred",
    "idx_events_episode",
    "idx_event_obs_links_observation",
    "idx_detections_detected",
    "idx_detections_rule_detected",
    "idx_detections_scope",
    "idx_detections_episode",
    "idx_evidence_links_identifier",
    "idx_health_key_time",
    "idx_reasoning_requests_created",
    "idx_reasoning_requests_status",
    "idx_reasoning_outcomes_request",
    "idx_reasoning_outcomes_created",
    "idx_recommendations_created_at",
    "idx_recommendations_risk_tier",
    "idx_action_proposals_created",
    "idx_action_approvals_proposal",
    "idx_action_executions_proposal",
    "idx_action_audit_proposal",
])





@pytest.mark.storage
def test_schema_has_every_table_and_index_declared_in_spec(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_schema.db"
    conn = sqlite3.connect(db_file)
    conn.execute("PRAGMA foreign_keys = ON;")

    clock = ManualClock(start_monotonic=1000.0)
    migrator = Migrator()
    migrator.apply(conn, clock)

    tables_cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
    actual_tables = {row[0] for row in tables_cursor.fetchall()}
    assert actual_tables == EXPECTED_TABLES

    indexes_cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%';")
    actual_indexes = {row[0] for row in indexes_cursor.fetchall()}
    assert EXPECTED_INDEXES.issubset(actual_indexes)

    conn.close()


@pytest.mark.storage
def test_every_timestamp_column_is_text_not_real_or_integer(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_time_cols.db"
    conn = sqlite3.connect(db_file)
    migrator = Migrator()
    migrator.apply(conn, ManualClock())

    for table in EXPECTED_TABLES:
        pragma_cursor = conn.execute(f"PRAGMA table_info({table});")
        for col_info in pragma_cursor.fetchall():
            col_name = col_info[1]
            col_type = col_info[2].upper()
            if col_name.endswith("_utc") or col_name == "applied_at":
                assert col_type == "TEXT", f"Column {table}.{col_name} has type {col_type}, expected TEXT!"

    conn.close()


@pytest.mark.storage
def test_foreign_keys_are_enforced_after_open(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_fk.db"
    conn = sqlite3.connect(db_file)
    conn.execute("PRAGMA foreign_keys = ON;")

    migrator = Migrator()
    migrator.apply(conn, ManualClock())

    # Try inserting an event_observation_link pointing to non-existent event
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO event_observation_links (event_id, observation_id, position) VALUES (?, ?, ?);",
            ("non-existent-event", "obs-1", 0),
        )

    conn.close()
