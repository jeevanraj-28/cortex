"""Tests for Phase 2 CLI commands: events tail, events stats, detect tail, detect stats, replay.
"""
from __future__ import annotations

import json
import pathlib

from click.testing import CliRunner

from cortex_v1.cli import cli


def test_cli_events_tail_and_stats() -> None:
    runner = CliRunner()

    res_stats = runner.invoke(cli, ["events", "stats", "--json"])
    assert res_stats.exit_code == 0
    stats_data = json.loads(res_stats.output)
    assert "events_published" in stats_data or "buffer" in stats_data

    res_tail = runner.invoke(cli, ["events", "tail", "--count", "10", "--json"])
    assert res_tail.exit_code == 0
    tail_data = json.loads(res_tail.output)
    assert isinstance(tail_data, list)


def test_cli_detect_tail_and_stats() -> None:
    runner = CliRunner()

    res_stats = runner.invoke(cli, ["detect", "stats", "--json"])
    assert res_stats.exit_code == 0
    stats_data = json.loads(res_stats.output)
    assert "total_detectors" in stats_data or "suppressor" in stats_data

    res_tail = runner.invoke(cli, ["detect", "tail", "--count", "5", "--json"])
    assert res_tail.exit_code == 0
    tail_data = json.loads(res_tail.output)
    assert isinstance(tail_data, list)


def test_cli_replay_command() -> None:
    runner = CliRunner()
    scenario_path = pathlib.Path(__file__).parent / "golden" / "rapid_spawn.json"

    res = runner.invoke(cli, ["replay", str(scenario_path), "--json"])
    assert res.exit_code == 0
    output_data = json.loads(res.output)
    assert "detections" in output_data
    assert len(output_data["detections"]) >= 1
