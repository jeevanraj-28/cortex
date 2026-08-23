"""Deterministic test SQLite store builder for Phase 4 explanation golden scenarios.
"""
from __future__ import annotations

import pathlib
from datetime import UTC, datetime

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.engine import StorageEngine

__all__ = ["build_golden_db"]


def build_golden_db(
    db_path: pathlib.Path,
    *,
    events: list[tuple[str, str, str, str, str, str | None, str]] | None = None,
    detections: list[tuple[str, str, str, str, str, str, str]] | None = None,
    episodes: list[tuple[str, str, str, str | None, str, str, str]] | None = None,
    now_utc: datetime | None = None,
) -> StorageEngine:
    """Initialize a migrated schema v1 SQLite DB and populate with scripted rows."""
    clock = ManualClock(now_utc or datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC))
    config = StorageConfig(database_path=db_path)
    engine = StorageEngine(config, clock=clock)
    engine.start()

    if events:
        for ev in events:
            engine.execute_write_sync(
                "INSERT INTO events (event_id, sequence, event_type, occurred_at_utc, monotonic_ts, actor_id, actor_label, resource_id, severity, confidence, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
                (ev[0], 1, ev[1], ev[2], 100.0, ev[3] if ev[3] else None, ev[4] if ev[4] else None, None, "MEDIUM", 80, ev[6]),
            )

    if detections:
        for det in detections:
            engine.execute_write_sync(
                "INSERT INTO detections (detection_id, rule_id, rule_version, title, description, severity, confidence, detected_at_utc, status, episode_id, score) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
                (det[0], det[1], "1.0.0", det[2], det[3], det[4], "MEDIUM", det[5], "CONFIRMED", det[6] if det[6] else None, 8),
            )

    if episodes:
        for ep in episodes:
            engine.execute_write_sync(
                "INSERT INTO episodes (episode_id, opened_at_utc, closed_at_utc, close_reason, severity, completeness, leading_detection_id, primary_actor_id, primary_resource, recurrence_count, summary, missing_evidence_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
                (ep[0], ep[1], ep[2], ep[3], ep[4], ep[5], "det-1", None, None, 0, "Episode summary", "[]"),
            )

    return engine
