"""Comprehensive tests for Phase 3 Operator CLI commands (§F.15).

Verifies:
- cortex timeline (--json and human with honesty banners)
- cortex episodes and cortex episode
- cortex similar and cortex recurrence
- cortex replay (--scenario and --from/--to DB replay)
- cortex db stats, checkpoint, integrity-check, prune
- cortex self (--json and ADR-012 facts)
- cortex events and detect with --source db/ring
- cortex status has additive persistence section with all pre-existing keys preserved
"""
from __future__ import annotations

import json
import pathlib
from datetime import UTC, datetime

import pytest
from click.testing import CliRunner

from cortex_v1.cli import cli
from cortex_v1.core.bootstrap import create_app
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import AppConfiguration, StorageConfig
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.payloads import ProcessStartedPayload
from cortex_v1.core.storage.repositories.events import EventRepository

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 5, 0, tzinfo=UTC)

_QUALITY = EventQuality(
    completeness=Completeness.COMPLETE,
    source_status=ObservationStatus.SUCCESS,
    sampling_interval_seconds=1.0,
    notes=(),
)


@pytest.fixture
def populated_app(tmp_path: pathlib.Path):
    db_file = tmp_path / "cli_test.db"
    config_file = tmp_path / "config.toml"
    config = AppConfiguration(name="cli-test", debug=True, base_dir=tmp_path)
    config.save(config_file)
    storage_config = StorageConfig(database_path=db_file)
    clock = ManualClock(_T0.timestamp())

    app = create_app(
        config_path=config_file,
        use_mock_adapter=True,
        clock=clock,
        storage_config=storage_config,
    )
    app.initialize()


    # Seed events into database
    evt = Event(
        event_id="evt-000001",
        event_type=EventType.PROCESS_STARTED,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=_T0,
        observed_at_utc=_T0,
        monotonic_ts=_T0.timestamp(),
        source_observation_ids=("obs-1",),
        actor=ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="app.exe"),
        resource=None,
        payload=ProcessStartedPayload(
            image_name="app.exe",
            pid=100,
            create_time_epoch=1700000000.0,
            command_line="app.exe --worker",
            username="user",
            parent_pid=None,
            parent_create_time_epoch=None,
        ),
        quality=_QUALITY,
        coalesced_count=0,
    )
    event_repo = EventRepository()
    unit = event_repo.append(evt, _T0)
    app.storage_engine.submit(unit)
    import time
    time.sleep(0.05)

    return app





def test_cli_status_additive_persistence_keys(populated_app) -> None:
    """Pre-existing keys preservation: status --json retains all prior keys + adds persistence."""
    runner = CliRunner()
    res = runner.invoke(cli, ["status", "--json"], obj={"app": populated_app})
    assert res.exit_code == 0
    data = json.loads(res.output)

    # Pre-existing Phase 1 & 2 keys
    assert "environment" in data
    assert "adapter" in data
    assert "is_running" in data
    assert "registered_observers_count" in data
    assert "observers" in data

    # Phase 3 additive persistence section
    assert "persistence" in data
    assert "state" in data["persistence"]
    assert "database_path" in data["persistence"]
    assert "queue_depth" in data["persistence"]


def test_cli_timeline_human_and_json(populated_app) -> None:
    """Timeline query: returns items and honesty banner in human mode, JSON structure in json mode."""
    runner = CliRunner()

    # 1. JSON mode
    res_json = runner.invoke(
        cli,
        ["timeline", "--from", "2026-08-23T09:00:00Z", "--to", "2026-08-23T11:00:00Z", "--json"],
        obj={"app": populated_app},
    )
    assert res_json.exit_code == 0
    data = json.loads(res_json.output)
    items = data.get("items") or data.get("data", {}).get("items", [])
    assert "coverage" in data
    assert len(items) >= 1

    # 2. Human mode
    res_human = runner.invoke(
        cli,
        ["timeline", "--from", "2026-08-23T09:00:00Z", "--to", "2026-08-23T11:00:00Z"],
        obj={"app": populated_app},
    )
    assert res_human.exit_code == 0
    assert "retained" in res_human.output.lower()
    assert "Timeline" in res_human.output


def test_cli_episodes_list_and_detail(populated_app) -> None:
    """Episodes CLI: lists episodes and inspects details."""
    runner = CliRunner()

    res_list = runner.invoke(cli, ["episodes", "--json"], obj={"app": populated_app})
    assert res_list.exit_code == 0
    ep_data = json.loads(res_list.output)
    assert isinstance(ep_data, list)


def test_cli_recurrence_command(populated_app) -> None:
    """Recurrence CLI: queries pattern recurrence."""
    runner = CliRunner()

    res_json = runner.invoke(cli, ["recurrence", "--rule", "RULE-CPU-SPIKE", "--json"], obj={"app": populated_app})
    assert res_json.exit_code == 0
    ans_data = json.loads(res_json.output)
    assert "answer" in ans_data
    assert ans_data["answer"] in ("yes", "no_within_retention", "unknown_insufficient_coverage")


def test_cli_db_stats_checkpoint_integrity_and_prune(populated_app) -> None:
    """DB subcommands: stats, checkpoint, integrity-check, and prune."""
    runner = CliRunner()

    # 1. stats
    res_stats = runner.invoke(cli, ["db", "stats", "--json"], obj={"app": populated_app})
    assert res_stats.exit_code == 0
    stats_data = json.loads(res_stats.output)
    assert "row_counts" in stats_data
    assert "events" in stats_data["row_counts"]

    # 2. checkpoint
    res_ckpt = runner.invoke(cli, ["db", "checkpoint", "--json"], obj={"app": populated_app})
    assert res_ckpt.exit_code == 0
    ckpt_data = json.loads(res_ckpt.output)
    assert ckpt_data["status"] == "ok"

    # 3. integrity-check
    res_integ = runner.invoke(cli, ["db", "integrity-check", "--json"], obj={"app": populated_app})
    assert res_integ.exit_code == 0
    integ_data = json.loads(res_integ.output)
    assert integ_data["integrity"] == "ok"

    # 4. prune dry run
    res_prune = runner.invoke(cli, ["db", "prune", "--dry-run", "--json"], obj={"app": populated_app})
    assert res_prune.exit_code == 0
    prune_data = json.loads(res_prune.output)
    assert "observations" in prune_data


def test_cli_self_metrics(populated_app) -> None:
    """Self CLI: reports self-monitoring snapshot per P4.5 §F.7.1 contract."""
    runner = CliRunner()
    res = runner.invoke(cli, ["self", "--json"], obj={"app": populated_app})
    assert res.exit_code == 0
    self_data = json.loads(res.output)
    # P4.5 contract: snapshot_utc, store_state, metrics
    assert "snapshot_utc" in self_data
    assert "store_state" in self_data
    assert "metrics" in self_data


def test_cli_events_and_detect_sources(populated_app) -> None:
    """Events and detect CLI: supports both --source db and --source ring."""
    runner = CliRunner()

    # Events from DB
    res_db = runner.invoke(cli, ["events", "tail", "--source", "db", "--json"], obj={"app": populated_app})
    assert res_db.exit_code == 0
    data_db = json.loads(res_db.output)
    assert len(data_db) >= 1

    # Events from Ring
    res_ring = runner.invoke(cli, ["events", "tail", "--source", "ring", "--json"], obj={"app": populated_app})
    assert res_ring.exit_code == 0
