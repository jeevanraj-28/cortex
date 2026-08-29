"""Tests for P5.9 Reasoning CLI commands (§F.14).

Verifies cortex reason and cortex model status.
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from click.testing import CliRunner

from cortex_v1.cli import cli
from cortex_v1.core.clock import SystemClock
from cortex_v1.core.storage.migrator import Migrator


@pytest.fixture
def cli_runner(tmp_path: pathlib.Path) -> tuple[CliRunner, pathlib.Path]:
    db_file = tmp_path / "cortex.db"
    conn = sqlite3.connect(db_file)
    migrator = Migrator()
    migrator.apply(conn, SystemClock())
    conn.close()

    runner = CliRunner()
    return runner, tmp_path


@pytest.mark.reasoning
def test_cli_reason_human_mode_shows_degradation_banner_for_null_provider(cli_runner: tuple[CliRunner, pathlib.Path]) -> None:
    """cortex reason shows degradation banner when provider is null."""
    runner, base_dir = cli_runner
    now = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC)
    from_iso = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    to_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    res = runner.invoke(
        cli,
        [
            "reason",
            "--question-kind",
            "why_slow_now",
            "--from",
            from_iso,
            "--to",
            to_iso,
        ],
    )
    assert res.exit_code == 0
    assert "DEGRADATION" in res.output or "NullReasoner" in res.output
    assert "Integrity" in res.output or "Claims" in res.output or "null" in res.output


@pytest.mark.reasoning
def test_cli_reason_json_mode_outputs_valid_schema(cli_runner: tuple[CliRunner, pathlib.Path]) -> None:
    """cortex reason --json outputs valid JSON matching documented shape."""
    runner, base_dir = cli_runner
    now = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC)
    from_iso = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    to_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    res = runner.invoke(
        cli,
        [
            "reason",
            "--question-kind",
            "why_slow_now",
            "--from",
            from_iso,
            "--to",
            to_iso,
            "--json",
        ],
    )
    assert res.exit_code == 0
    parsed = json.loads(res.output)
    assert isinstance(parsed, dict)
    assert parsed.get("provider_id") == "null"
    assert "claims" in parsed


@pytest.mark.reasoning
def test_cli_model_status_human_and_json(cli_runner: tuple[CliRunner, pathlib.Path]) -> None:
    """cortex model status displays provider and model info."""
    runner, base_dir = cli_runner

    # Human mode
    res = runner.invoke(cli, ["model", "status"])
    assert res.exit_code == 0
    assert "Provider" in res.output or "Status" in res.output or "null" in res.output

    # JSON mode
    res_json = runner.invoke(cli, ["model", "status", "--json"])
    assert res_json.exit_code == 0
    parsed = json.loads(res_json.output)
    assert parsed.get("provider_id") in ("null", "ollama")
    assert "model_status" in parsed


@pytest.mark.reasoning
def test_cli_reason_rejects_invalid_question_kind(cli_runner: tuple[CliRunner, pathlib.Path]) -> None:
    """cortex reason rejects invalid question kinds with exit code 2."""
    runner, base_dir = cli_runner
    now = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC)
    from_iso = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    to_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    res = runner.invoke(
        cli,
        [
            "reason",
            "--question-kind",
            "invalid_kind",
            "--from",
            from_iso,
            "--to",
            to_iso,
        ],
    )
    assert res.exit_code != 0
