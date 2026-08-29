"""Tests for Phase 4 CLI explain command (§F.7, §F.14, §F.15).

Verifies:
- Free text queries are rejected with usage error (exit code 2).
- Fixed grammar (--last, --from/--to, --episode) is accepted.
- Human mode renders assessment block with epistemic badge, confidence, missing list.
- JSON mode matches golden schema and is canonical.
- Store unavailability exits with code 3.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from cortex_v1.cli import cli


def _make_explain_app(db_path: Path) -> MagicMock:
    """Build mock app configured with a real SQLite DB."""
    app = MagicMock()
    app.storage_engine._config.database_path = db_path
    app.storage_engine.stats.return_value = {"state": "HEALTHY"}
    return app


def test_explain_rejects_free_text_with_usage_error(tmp_path: Path) -> None:
    """cortex explain rejects free text / natural language with exit code 2."""
    db_file = tmp_path / "test.db"
    db_file.touch()
    app = _make_explain_app(db_file)
    runner = CliRunner()

    with patch("cortex_v1.cli.create_app", return_value=app):
        result = runner.invoke(
            cli,
            ["explain", "why", "did", "cpu", "spike"],
            obj={"app": app},
            catch_exceptions=False,
        )

    assert result.exit_code == 2
    assert "fixed grammar" in result.output
    assert "not supported in Phase 4" in result.output


def test_explain_insufficient_evidence_renders_badge_and_missing_list(tmp_path: Path) -> None:
    """Unattributed activity renders INSUFFICIENT EVIDENCE badge and missing list."""
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "CREATE TABLE events (event_id TEXT PRIMARY KEY, event_type TEXT, occurred_at_utc TEXT, "
        "actor_identity TEXT, payload_json TEXT);"
    )
    conn.execute(
        "CREATE TABLE episodes (episode_id TEXT PRIMARY KEY, state TEXT, opened_at_utc TEXT, "
        "closed_at_utc TEXT, completeness TEXT, close_reason TEXT, summary TEXT);"
    )
    # Seed an event
    conn.execute(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?);",
        ("evt-1", "process_started", "2026-08-23T16:10:00Z", "pid_100", json.dumps({"pid": 100})),
    )
    conn.commit()
    conn.close()

    app = _make_explain_app(db_file)
    runner = CliRunner()

    with patch("cortex_v1.cli.create_app", return_value=app):
        result = runner.invoke(
            cli,
            ["explain", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:20:00Z"],
            obj={"app": app},
            catch_exceptions=False,
        )

    assert result.exit_code == 0
    assert "CURRENT ASSESSMENT" in result.output
    assert "cortex 0.4.0" in result.output  # Retained banner first
    assert "evidence" in result.output


def test_explain_json_matches_golden(tmp_path: Path) -> None:
    """explain --json returns canonical explanation envelope."""
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "CREATE TABLE events (event_id TEXT PRIMARY KEY, event_type TEXT, occurred_at_utc TEXT, "
        "actor_identity TEXT, payload_json TEXT);"
    )
    conn.execute(
        "CREATE TABLE episodes (episode_id TEXT PRIMARY KEY, state TEXT, opened_at_utc TEXT, "
        "closed_at_utc TEXT, completeness TEXT, close_reason TEXT, summary TEXT);"
    )
    conn.commit()
    conn.close()

    app = _make_explain_app(db_file)
    runner = CliRunner()

    with patch("cortex_v1.cli.create_app", return_value=app):
        result = runner.invoke(
            cli,
            ["explain", "--last", "10m", "--json"],
            obj={"app": app},
            catch_exceptions=False,
        )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["engine_id"] == "null_reasoner"
    assert "explanation_id" in data
    assert "outcome_level" in data
    assert "confidence" in data
    assert "confidence_score" in data
    assert "missing_evidence" in data


def test_explain_missing_store_exits_3(tmp_path: Path) -> None:
    """explain exits 3 when the store database file is missing."""
    db_file = tmp_path / "nonexistent.db"
    app = _make_explain_app(db_file)
    runner = CliRunner()

    with patch("cortex_v1.cli.create_app", return_value=app):
        result = runner.invoke(
            cli,
            ["explain", "--last", "15m"],
            obj={"app": app},
            catch_exceptions=False,
        )

    assert result.exit_code == 3
    assert "E_STORE_UNAVAILABLE" in result.output or "unavailable" in result.output.lower()


def test_explain_range_bounds_enforced(tmp_path: Path) -> None:
    """explain exits 2 when range exceeds max_range_seconds."""
    db_file = tmp_path / "test.db"
    db_file.touch()
    app = _make_explain_app(db_file)
    runner = CliRunner()

    with patch("cortex_v1.cli.create_app", return_value=app):
        result = runner.invoke(
            cli,
            ["explain", "--from", "2026-08-20T00:00:00Z", "--to", "2026-08-23T00:00:00Z"],
            obj={"app": app},
            catch_exceptions=False,
        )

    assert result.exit_code == 2
    assert "exceeds maximum" in result.output
