"""Tests for Evidence Export Bundle and Redaction Pipeline (§F.8).

Verifies:
- Bundle layout and deterministic output across runs (byte-identical).
- SHA-256 manifest integrity matches real file part hashes.
- Command-line, username, and path redaction defaults.
- Manifest records opt-in when --include-command-lines is passed.
- Formula/macro injection neutralization in CSV exports.
- Range bounds enforcement (exit code 2).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from cortex_v1.cli import cli
from cortex_v1.presentation.export.bundle import ExportBundleBuilder
from cortex_v1.presentation.export.redaction import Redactor, format_csv_row, sanitize_csv_cell


def _seed_test_db(db_path: Path) -> None:
    """Populate an SQLite database with sample events, detections, and episodes."""
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE events (event_id TEXT PRIMARY KEY, event_type TEXT, schema_version INTEGER, "
        "lane TEXT, occurred_at_utc TEXT, observed_at_utc TEXT, actor_identity TEXT, "
        "actor_display_name TEXT, payload_json TEXT);"
    )
    conn.execute(
        "CREATE TABLE detections (detection_id TEXT PRIMARY KEY, rule_id TEXT, scope_key TEXT, "
        "severity TEXT, confidence TEXT, detected_at_utc TEXT, summary TEXT, "
        "recurrence_count INTEGER, context_json TEXT);"
    )
    conn.execute(
        "CREATE TABLE episodes (episode_id TEXT PRIMARY KEY, state TEXT, opened_at_utc TEXT, "
        "closed_at_utc TEXT, completeness TEXT, close_reason TEXT, summary TEXT, "
        "event_count INTEGER, detection_count INTEGER);"
    )
    conn.execute(
        "CREATE TABLE observations (observation_id TEXT PRIMARY KEY, schema_version INTEGER, "
        "capability TEXT, observed_at_utc TEXT, status TEXT, value_json TEXT);"
    )

    # Insert test events
    conn.execute(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
        (
            "evt-001",
            "process_started",
            1,
            "critical",
            "2026-08-23T16:10:00Z",
            "2026-08-23T16:10:00Z",
            "pid_100_1724430000",
            "/usr/bin/python3",
            json.dumps({
                "command_line": "python3 /secret/path/script.py --arg1 val",
                "image_name": "/usr/bin/python3",
                "username": "alice",
                "pid": 100,
            }),
        ),
    )
    # Insert formula injection candidate event
    conn.execute(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
        (
            "evt-002",
            "process_started",
            1,
            "critical",
            "2026-08-23T16:12:00Z",
            "2026-08-23T16:12:00Z",
            "=cmd|' /c calc'!A1",
            "hostile.exe",
            json.dumps({
                "command_line": "+SUM(A1:A10)",
                "image_name": "@hostile.exe",
                "username": "-admin",
                "pid": 200,
            }),
        ),
    )

    conn.commit()
    conn.close()


def test_export_bundle_byte_identical_twice(tmp_path: Path) -> None:
    """Two exports of the same range with the same fixed clock and salt are byte-identical."""
    db_file = tmp_path / "test.db"
    _seed_test_db(db_file)

    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"

    fixed_now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    fixed_from = datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC)
    fixed_to = datetime(2026, 8, 23, 16, 20, 0, tzinfo=UTC)

    fixed_salt = "0123456789abcdef"
    redactor1 = Redactor(salt=fixed_salt, salt_id="fixed_salt_id")
    redactor2 = Redactor(salt=fixed_salt, salt_id="fixed_salt_id")

    builder1 = ExportBundleBuilder(db_file, redactor=redactor1)
    builder2 = ExportBundleBuilder(db_file, redactor=redactor2)

    manifest1 = builder1.build_bundle(out1, from_utc=fixed_from, to_utc=fixed_to, now_utc=fixed_now)
    manifest2 = builder2.build_bundle(out2, from_utc=fixed_from, to_utc=fixed_to, now_utc=fixed_now)

    # Manifests match
    assert manifest1.to_dict() == manifest2.to_dict()

    # All files match byte-for-byte
    for f1 in out1.iterdir():
        f2 = out2 / f1.name
        assert f2.exists(), f"Missing file {f1.name} in run 2"
        assert f1.read_bytes() == f2.read_bytes(), f"Mismatch in {f1.name}"


def test_export_manifest_checksums_match_parts(tmp_path: Path) -> None:
    """Every SHA-256 hash in manifest.json strictly matches the real file content."""
    db_file = tmp_path / "test.db"
    _seed_test_db(db_file)

    out_dir = tmp_path / "export_checksum"
    fixed_now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    builder = ExportBundleBuilder(db_file)
    manifest = builder.build_bundle(
        out_dir,
        from_utc=datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC),
        to_utc=datetime(2026, 8, 23, 16, 20, 0, tzinfo=UTC),
        now_utc=fixed_now,
    )

    for part in manifest.parts:
        part_file = out_dir / part.name
        assert part_file.exists()
        real_hash = hashlib.sha256(part_file.read_bytes()).hexdigest()
        assert real_hash == part.sha256
        assert len(part_file.read_bytes()) == part.bytes


def test_export_redacts_command_lines_by_default(tmp_path: Path) -> None:
    """By default, command lines are hashed with arg count and paths are reduced to basenames."""
    db_file = tmp_path / "test.db"
    _seed_test_db(db_file)

    out_dir = tmp_path / "export_redacted"
    fixed_now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    builder = ExportBundleBuilder(db_file, include_command_lines=False)
    manifest = builder.build_bundle(
        out_dir,
        from_utc=datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC),
        to_utc=datetime(2026, 8, 23, 16, 20, 0, tzinfo=UTC),
        now_utc=fixed_now,
    )

    assert manifest.redaction["command_lines"] == "hashed"
    assert manifest.redaction["paths"] == "basename_only"

    # Inspect events.ndjson
    events_file = out_dir / "events.ndjson"
    content = events_file.read_text(encoding="utf-8")
    assert "/secret/path/script.py" not in content  # Raw command line not present
    assert "alice" not in content  # Raw username not present
    assert "user_" in content  # Redacted username present
    assert "python3" in content  # Basename path present


def test_export_opt_in_is_recorded_in_manifest(tmp_path: Path) -> None:
    """When include_command_lines=True, manifest records command_lines='plain'."""
    db_file = tmp_path / "test.db"
    _seed_test_db(db_file)

    out_dir = tmp_path / "export_plain"
    fixed_now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    builder = ExportBundleBuilder(db_file, include_command_lines=True)
    manifest = builder.build_bundle(
        out_dir,
        from_utc=datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC),
        to_utc=datetime(2026, 8, 23, 16, 20, 0, tzinfo=UTC),
        now_utc=fixed_now,
    )

    assert manifest.redaction["command_lines"] == "plain"
    events_file = out_dir / "events.ndjson"
    content = events_file.read_text(encoding="utf-8")
    assert "/secret/path/script.py" in content  # Plain command line present on opt-in


def test_csv_formula_injection_neutralized(tmp_path: Path) -> None:
    """Cells beginning with =, +, -, @, TAB or CR are safely escaped with leading single quote."""
    # Direct function testing
    assert sanitize_csv_cell("=cmd|' /c calc'!A1") == "'=cmd|' /c calc'!A1"
    assert sanitize_csv_cell("+SUM(A1:A10)") == "'+SUM(A1:A10)"
    assert sanitize_csv_cell("-123") == "'-123"
    assert sanitize_csv_cell("@attack") == "'@attack"
    assert sanitize_csv_cell("\tleading_tab") == "'\tleading_tab"
    assert sanitize_csv_cell("\rleading_cr") == "'\rleading_cr"
    assert sanitize_csv_cell("safe_string") == "safe_string"

    # Test full row formatting
    row = format_csv_row(["=cmd|' /c calc'!A1", "normal"])
    assert row.startswith('"\'=cmd|')
    assert row.endswith('\r\n')

    # Test CSV generation in bundle builder
    db_file = tmp_path / "test.db"
    _seed_test_db(db_file)

    out_dir = tmp_path / "export_csv"
    fixed_now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    builder = ExportBundleBuilder(db_file)
    builder.build_bundle(
        out_dir,
        from_utc=datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC),
        to_utc=datetime(2026, 8, 23, 16, 20, 0, tzinfo=UTC),
        now_utc=fixed_now,
        export_format="csv",
    )

    csv_file = out_dir / "events.csv"
    assert csv_file.exists()
    csv_text = csv_file.read_text(encoding="utf-8")
    assert "'=cmd|" in csv_text


def test_export_respects_range_bounds(tmp_path: Path) -> None:
    """cortex export CLI enforces max range bounds with exit code 2."""
    db_file = tmp_path / "test.db"
    db_file.touch()
    app = MagicMock()
    app.storage_engine._config.database_path = db_file
    runner = CliRunner()

    with patch("cortex_v1.cli.create_app", return_value=app):
        result = runner.invoke(
            cli,
            ["export", "--from", "2026-08-20T00:00:00Z", "--to", "2026-08-23T00:00:00Z"],
            obj={"app": app},
            catch_exceptions=False,
        )

    assert result.exit_code == 2
    assert "exceeds maximum" in result.output
