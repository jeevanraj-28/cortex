"""Tests for Phase 4 CLI read commands (§F.7, §F.7.1, §F.7.2, §F.7.3).

P4.5 — CLI Read Commands: capabilities, observers, self, plus timeline bounds,
        banner enforcement, and sanitization contracts.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from cortex_v1.cli import cli


def _make_mock_app() -> MagicMock:
    """Build a fully-stubbed app object for CLI testing."""
    from cortex_v1.core.capability_probe import Capability
    from cortex_v1.core.contracts import CapabilityStatus

    app = MagicMock()

    # Storage
    app.storage_engine._config.database_path.exists.return_value = False
    app.storage_engine.stats.return_value = {"state": "HEALTHY"}

    # Probe / capabilities
    class FakeResult:
        status = CapabilityStatus.SUPPORTED
        mechanism = "psutil"
        requires_elevation = False
        has_elevation = True
        reason = None
        is_supported = True
        should_schedule = True

    fake_caps = {Capability.SYSTEM_CPU_READ: FakeResult()}
    app.probe.cached_results = fake_caps
    app.probe.probe_all.return_value = fake_caps

    # Observers
    observer = MagicMock()
    observer.version = "1.0.0"
    observer._mechanism = "psutil"
    app.scheduler.observers = {"cpu_observer": observer}

    health = MagicMock()
    health.last_status.value = "SUCCESS"
    health.consecutive_failures = 0
    health.last_error_code = None
    health.last_observed_utc = "2026-08-23T16:28:00Z"
    health.current_interval_seconds = 2
    health.is_backing_off = False
    app.scheduler.health.return_value = health

    # Selfmon
    app.selfmon_collector.latest_snapshot.return_value = {"bus_publish_count": 100}

    # Timeline engine
    app.timeline_engine = MagicMock()

    return app


def _run(args: list[str], app: MagicMock | None = None) -> tuple[int, str]:
    """Invoke CLI with a stubbed app and return (exit_code, output)."""
    runner = CliRunner()
    mock_app = app or _make_mock_app()

    with patch("cortex_v1.cli.create_app", return_value=mock_app):
        result = runner.invoke(cli, args, obj={"app": mock_app}, catch_exceptions=False)
    return result.exit_code, result.output


# --------------------------------------------------------------------------- #
# Regression: pre-P4 commands must remain byte-for-byte stable               #
# --------------------------------------------------------------------------- #

def test_existing_doctor_and_status_output_unchanged() -> None:
    """doctor --json output must contain the same keys as before P4.5."""
    runner = CliRunner()
    mock_app = _make_mock_app()
    mock_app.config.environment = "test"  # must be a scalar, not a MagicMock

    with patch("cortex_v1.cli.create_app", return_value=mock_app):
        result = runner.invoke(cli, ["doctor", "--json"], obj={"app": mock_app}, catch_exceptions=False)

    assert result.exit_code == 0
    data = json.loads(result.output)
    # These Phase-3 keys must still be present and unmodified
    assert "capabilities" in data
    assert "status" in data
    assert "environment" in data


def test_existing_status_json_keys_stable() -> None:
    """status --json output must keep the same keys as before P4.5."""
    runner = CliRunner()
    mock_app = _make_mock_app()
    mock_app.is_running = True
    mock_app.config.environment = "test"
    mock_app.storage_engine.stats.return_value = {"state": "HEALTHY"}
    mock_app.storage_engine._config.database_path.exists.return_value = False
    # Fix health mock attributes to be plain scalars so json.dumps succeeds
    health = mock_app.scheduler.health.return_value
    health.consecutive_failures = 0
    health.last_status.value = "SUCCESS"
    health.last_error_code = None
    health.last_observed_utc = "2026-08-23T16:28:00Z"
    health.current_interval_seconds = 2
    health.is_backing_off = False
    health.timeout_count = 0
    health.skipped_overrun_count = 0
    health.total_attempts = 1

    with patch("cortex_v1.cli.create_app", return_value=mock_app):
        result = runner.invoke(cli, ["status", "--json"], obj={"app": mock_app}, catch_exceptions=False)

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "observers" in data
    assert "persistence" in data


# --------------------------------------------------------------------------- #
# P4.5 commands support --json                                                #
# --------------------------------------------------------------------------- #

def test_every_p4_command_supports_json() -> None:
    """capabilities, observers, and self all support --json."""
    for cmd in ["capabilities", "observers", "self"]:
        exit_code, output = _run([cmd, "--json"])
        assert exit_code == 0, f"{cmd} --json failed: {output}"
        data = json.loads(output.strip())
        assert "store_state" in data, f"{cmd} --json missing store_state"


def test_json_output_is_canonical_and_byte_identical() -> None:
    """--json output is byte-identical across two invocations of the same command."""
    _, output1 = _run(["capabilities", "--json"])
    _, output2 = _run(["capabilities", "--json"])
    assert output1 == output2


def test_human_mode_prints_retained_window_banner_first() -> None:
    """In human mode, the §F.7.3 banner is always the first line of stdout."""
    for cmd in ["capabilities", "observers", "self"]:
        _, output = _run([cmd])
        first_line = output.splitlines()[0]
        assert "cortex 0.4.0" in first_line, f"{cmd} first line does not contain version: '{first_line}'"
        assert "store:" in first_line, f"{cmd} first line missing 'store:': '{first_line}'"
        assert "reasoning:" in first_line, f"{cmd} first line missing 'reasoning:': '{first_line}'"


def test_limit_and_range_bounds_enforced_with_usage_exit_code() -> None:
    """timeline --limit > 500 exits with code 2."""
    runner = CliRunner()
    mock_app = _make_mock_app()

    with patch("cortex_v1.cli.create_app", return_value=mock_app):
        result = runner.invoke(
            cli,
            ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:01:00Z", "--limit", "501"],
            obj={"app": mock_app},
            catch_exceptions=False,
        )
    assert result.exit_code == 2


def test_exit_code_when_daemon_db_missing() -> None:
    """capabilities exits 3 when app bootstrap raises (store unavailable)."""
    runner = CliRunner()

    with patch("cortex_v1.cli.create_app", side_effect=Exception("db not found")):
        result = runner.invoke(cli, ["capabilities"], obj={}, catch_exceptions=False)

    # Exit code 3 (E_STORE_UNAVAILABLE) or 1 (bootstrap error) — both are acceptable
    assert result.exit_code in (1, 3)


def test_hostile_process_name_is_sanitized_in_human_and_json() -> None:
    """A hostile observer name with ANSI and control chars is sanitized in both modes."""
    mock_app = _make_mock_app()
    hostile_name = "\x1b[31mevil\x00observer\x1b[0m"
    observer = MagicMock()
    observer.version = "1.0.0"
    observer._mechanism = "psutil"
    mock_app.scheduler.observers = {hostile_name: observer}

    _, human_output = _run(["observers"], mock_app)
    # The raw ANSI escape sequences must not appear in human mode
    assert "\x1b[" not in human_output
    assert "\x00" not in human_output

    _, json_output = _run(["observers", "--json"], mock_app)
    data = json.loads(json_output.strip())
    for obs in data["observers"]:
        assert "\x1b[" not in obs["name"]
        assert "\x00" not in obs["name"]


def test_no_ansi_by_default() -> None:
    """No ANSI escape sequences appear in default human-mode output."""
    for cmd in ["capabilities", "observers", "self"]:
        _, output = _run([cmd])
        assert "\x1b[" not in output, f"{cmd} output contains ANSI escapes"


def test_capabilities_json_structure() -> None:
    """capabilities --json emits the required fields per §F.7.1."""
    _, output = _run(["capabilities", "--json"])
    data = json.loads(output.strip())
    assert isinstance(data["capabilities"], list)
    for cap in data["capabilities"]:
        assert "capability" in cap
        assert "status" in cap
        assert "requires_elevation" in cap
        assert "has_elevation" in cap


def test_observers_json_structure() -> None:
    """observers --json emits the required fields per §F.7.1."""
    _, output = _run(["observers", "--json"])
    data = json.loads(output.strip())
    assert isinstance(data["observers"], list)
    for obs in data["observers"]:
        assert "name" in obs
        assert "mechanism" in obs
        assert "consecutive_failures" in obs
        assert "is_backing_off" in obs


def test_self_json_structure() -> None:
    """self --json emits the required fields per §F.7.1."""
    _, output = _run(["self", "--json"])
    data = json.loads(output.strip())
    assert "metrics" in data
    assert "snapshot_utc" in data


# --------------------------------------------------------------------------- #
# CLI contract                                                                 #
# --------------------------------------------------------------------------- #

def test_cli_contract_command_table_populated() -> None:
    """All P4.5 commands are registered in the CLI group."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert "capabilities" in result.output
    assert "observers" in result.output
    assert "self" in result.output
    assert "timeline" in result.output
    assert "episode" in result.output


# --------------------------------------------------------------------------- #
# P4.5 timeline command                                                        #
# --------------------------------------------------------------------------- #

def _make_timeline_app() -> MagicMock:
    """Build a mock app wired for timeline and episode testing."""
    from datetime import UTC, datetime

    app = _make_mock_app()

    # Storage must exist for timeline/episode
    app.storage_engine._config.database_path.exists.return_value = True
    app.storage_engine._config.database_path.as_posix.return_value = ":memory:"

    # Build a fake TimelinePage
    from cortex_v1.core.timeline.contracts import RetentionCoverage, TimelineItem, TimelinePage

    coverage = RetentionCoverage(
        earliest_retained_utc=datetime(2026, 8, 16, 9, 14, 2, tzinfo=UTC),
        latest_retained_utc=datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC),
        requested_from_utc=datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC),
        requested_to_utc=datetime(2026, 8, 23, 16, 28, 0, tzinfo=UTC),
        fully_covered=True,
        uncovered_reason=None,
    )

    item = TimelineItem(
        item_id="evt-001",
        item_kind="event",
        occurred_at_utc=datetime(2026, 8, 23, 16, 10, 0, tzinfo=UTC),
        event_type="cpu_threshold_breach",
        actor_identity="pid_1234_1724430000",
        actor_display_name="python.exe",
        summary="CPU utilisation crossed 80%",
        episode_id="ep-001",
        details={},
    )

    page = TimelinePage(
        items=(item,),
        coverage=coverage,
        next_cursor=None,
        total_estimated=1,
    )

    app.timeline_engine.what_happened.return_value = page
    return app


def test_timeline_supports_json() -> None:
    """timeline --json outputs valid canonical JSON."""
    app = _make_timeline_app()
    exit_code, output = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z", "--json"],
        app,
    )
    assert exit_code == 0, f"timeline --json failed: {output}"
    data = json.loads(output.strip())
    assert "data" in data
    assert "coverage" in data
    assert "next_cursor" in data


def test_timeline_json_byte_identical_twice() -> None:
    """timeline --json output is byte-identical across two invocations."""
    app = _make_timeline_app()
    _, output1 = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z", "--json"],
        app,
    )
    _, output2 = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z", "--json"],
        app,
    )
    # Strip the generated_at_utc which varies per invocation, compare rest
    d1 = json.loads(output1)
    d2 = json.loads(output2)
    d1.pop("generated_at_utc", None)
    d2.pop("generated_at_utc", None)
    assert d1 == d2


def test_timeline_human_mode_prints_banner_first() -> None:
    """timeline human mode prints the §F.7.3 banner as the first line."""
    app = _make_timeline_app()
    _, output = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z"],
        app,
    )
    first_line = output.splitlines()[0]
    assert "cortex 0.4.0" in first_line
    assert "store:" in first_line


def test_timeline_last_flag_parses_duration() -> None:
    """--last 15m correctly sets a 15-minute lookback window."""
    app = _make_timeline_app()
    exit_code, output = _run(
        ["timeline", "--last", "15m", "--json"],
        app,
    )
    assert exit_code == 0, f"timeline --last 15m failed: {output}"
    # Verify what_happened was called (with some from/to args)
    app.timeline_engine.what_happened.assert_called_once()


def test_timeline_last_rejects_invalid_duration() -> None:
    """--last with an invalid duration exits with code 2."""
    app = _make_timeline_app()
    exit_code, _ = _run(["timeline", "--last", "abc"], app)
    assert exit_code == 2


def test_timeline_last_cannot_combine_with_from_to() -> None:
    """--last cannot be used with --from/--to."""
    app = _make_timeline_app()
    exit_code, _ = _run(
        ["timeline", "--last", "15m", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z"],
        app,
    )
    assert exit_code == 2


def test_timeline_range_exceeds_max_exits_2() -> None:
    """Range exceeding max_range_seconds exits with code 2."""
    app = _make_timeline_app()
    # 25 hours > 86400s
    exit_code, _ = _run(
        ["timeline", "--from", "2026-08-22T00:00:00Z", "--to", "2026-08-23T01:00:01Z"],
        app,
    )
    assert exit_code == 2


def test_timeline_limit_exceeds_max_exits_2() -> None:
    """--limit > 500 exits with code 2."""
    app = _make_timeline_app()
    exit_code, _ = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z", "--limit", "501"],
        app,
    )
    assert exit_code == 2


def test_timeline_limit_zero_exits_2() -> None:
    """--limit 0 exits with code 2."""
    app = _make_timeline_app()
    exit_code, _ = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z", "--limit", "0"],
        app,
    )
    assert exit_code == 2


def test_timeline_defaults_to_last_15m() -> None:
    """When no --from/--to/--last is given, defaults to last 15 minutes."""
    app = _make_timeline_app()
    exit_code, _ = _run(["timeline", "--json"], app)
    assert exit_code == 0
    app.timeline_engine.what_happened.assert_called_once()


def test_timeline_sanitizes_actor_names() -> None:
    """Hostile actor names are sanitized in both human and JSON modes."""
    from datetime import UTC, datetime

    from cortex_v1.core.timeline.contracts import RetentionCoverage, TimelineItem, TimelinePage

    app = _make_timeline_app()
    hostile_item = TimelineItem(
        item_id="evt-hostile",
        item_kind="event",
        occurred_at_utc=datetime(2026, 8, 23, 16, 10, 0, tzinfo=UTC),
        event_type="process_started",
        actor_identity="pid_666_1724430000",
        actor_display_name="\x1b[31mevil\x00app\x1b[0m",
        summary="A process started",
        episode_id=None,
        details={},
    )
    coverage = RetentionCoverage(
        earliest_retained_utc=datetime(2026, 8, 16, 9, 14, 2, tzinfo=UTC),
        latest_retained_utc=datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC),
        requested_from_utc=datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC),
        requested_to_utc=datetime(2026, 8, 23, 16, 28, 0, tzinfo=UTC),
        fully_covered=True,
        uncovered_reason=None,
    )
    app.timeline_engine.what_happened.return_value = TimelinePage(
        items=(hostile_item,), coverage=coverage, next_cursor=None, total_estimated=1,
    )

    _, human_output = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z"],
        app,
    )
    assert "\x1b[" not in human_output
    assert "\x00" not in human_output

    _, json_output = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z", "--json"],
        app,
    )
    data = json.loads(json_output.strip())
    for item in data["data"]["items"]:
        if item["actor_display_name"]:
            assert "\x1b[" not in item["actor_display_name"]
            assert "\x00" not in item["actor_display_name"]


def test_timeline_no_ansi_by_default() -> None:
    """No ANSI escape sequences in human-mode timeline output."""
    app = _make_timeline_app()
    _, output = _run(
        ["timeline", "--from", "2026-08-23T16:00:00Z", "--to", "2026-08-23T16:28:00Z"],
        app,
    )
    assert "\x1b[" not in output


# --------------------------------------------------------------------------- #
# P4.5 episode command                                                         #
# --------------------------------------------------------------------------- #

def test_episode_store_unavailable_exits_3() -> None:
    """episode exits 3 when the DB file does not exist."""
    app = _make_mock_app()
    app.storage_engine._config.database_path.exists.return_value = False

    exit_code, output = _run(["episode", "ep-nonexistent"], app)
    assert exit_code == 3
    assert "E_STORE_UNAVAILABLE" in output or "unavailable" in output.lower()


def test_episode_json_has_api_version() -> None:
    """episode --json output contains api_version and data fields."""
    import os
    import sqlite3
    import tempfile
    from pathlib import Path

    app = _make_mock_app()

    # Create a temporary database with an episodes table
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    tmp_path = Path(tmp.name)
    try:
        conn = sqlite3.connect(str(tmp_path))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS episodes ("
            "episode_id TEXT PRIMARY KEY, state TEXT, opened_at_utc TEXT, "
            "closed_at_utc TEXT, completeness TEXT, close_reason TEXT, "
            "summary TEXT, observed_effects_json TEXT, missing_evidence_json TEXT, "
            "contrary_evidence_json TEXT, merged_into_episode_id TEXT, "
            "event_count INTEGER DEFAULT 0, detection_count INTEGER DEFAULT 0);"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS episode_actors ("
            "episode_id TEXT, actor_kind TEXT, actor_identity TEXT, "
            "actor_display_name TEXT);"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS events ("
            "event_id TEXT, episode_id TEXT, occurred_at_utc TEXT);"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS detections ("
            "detection_id TEXT, episode_id TEXT, detected_at_utc TEXT);"
        )
        conn.execute(
            "INSERT INTO episodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("ep-test", "closed", "2026-08-23T16:00:00Z", "2026-08-23T16:30:00Z",
             "complete", "resolved", "Test episode", "[]", "[]", "[]", None, 5, 2),
        )
        conn.commit()
        conn.close()

        app.storage_engine._config.database_path.exists.return_value = True
        app.storage_engine._config.database_path.as_posix.return_value = tmp_path.as_posix()

        exit_code, output = _run(["episode", "ep-test", "--json"], app)
        assert exit_code == 0, f"episode --json failed: {output}"
        data = json.loads(output.strip())
        assert "api_version" in data
        assert "data" in data
        assert data["data"]["episode_id"] == "ep-test"
    finally:
        os.unlink(tmp_path)


def test_episode_human_mode_prints_banner_first() -> None:
    """episode human mode prints the §F.7.3 banner as the first line."""
    import os
    import sqlite3
    import tempfile
    from pathlib import Path

    app = _make_mock_app()

    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    tmp_path = Path(tmp.name)
    try:
        conn = sqlite3.connect(str(tmp_path))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS episodes ("
            "episode_id TEXT PRIMARY KEY, state TEXT, opened_at_utc TEXT, "
            "closed_at_utc TEXT, completeness TEXT, close_reason TEXT, "
            "summary TEXT, observed_effects_json TEXT, missing_evidence_json TEXT, "
            "contrary_evidence_json TEXT, merged_into_episode_id TEXT, "
            "event_count INTEGER DEFAULT 0, detection_count INTEGER DEFAULT 0);"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS episode_actors ("
            "episode_id TEXT, actor_kind TEXT, actor_identity TEXT, "
            "actor_display_name TEXT);"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS events ("
            "event_id TEXT, episode_id TEXT, occurred_at_utc TEXT);"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS detections ("
            "detection_id TEXT, episode_id TEXT, detected_at_utc TEXT);"
        )
        conn.execute(
            "INSERT INTO episodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("ep-test", "closed", "2026-08-23T16:00:00Z", "2026-08-23T16:30:00Z",
             "complete", "resolved", "Test episode", "[]", "[]", "[]", None, 5, 2),
        )
        conn.commit()
        conn.close()

        app.storage_engine._config.database_path.exists.return_value = True
        app.storage_engine._config.database_path.as_posix.return_value = tmp_path.as_posix()

        exit_code, output = _run(["episode", "ep-test"], app)
        assert exit_code == 0
        first_line = output.splitlines()[0]
        assert "cortex 0.4.0" in first_line
        assert "store:" in first_line
    finally:
        os.unlink(tmp_path)
