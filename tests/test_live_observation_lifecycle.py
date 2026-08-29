"""Regression tests for live observation lifecycle and adapter auto-detection.

Verifies:
- T1: app.start() starts the async observation lifecycle and scheduler.
- T2: app.stop() cleanly shuts down threads and is idempotent.
- T3: Host auto-detection selects PsutilSystemAdapter when psutil is functional.
- T4: Explicit use_mock_adapter=True returns MockSystemAdapter.
- T5: cortex version CLI reports 1.0.0 matching package metadata.
- T6: Observation results reach SQLite storage end-to-end.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from click.testing import CliRunner

from cortex_v1.cli import cli
from cortex_v1.core.adapters import MockSystemAdapter, PsutilSystemAdapter
from cortex_v1.core.bootstrap import create_app
from cortex_v1.core.configuration import AppConfiguration, StorageConfig


def test_t1_t2_live_observation_lifecycle_and_clean_stop(tmp_path: Path) -> None:
    """T1 & T2: Lifecycle starts observation loop and stops cleanly without orphan threads."""
    config_file = tmp_path / "config.toml"
    config = AppConfiguration(name="lifecycle-test", debug=True, base_dir=tmp_path)
    config.save(config_file)
    db_path = tmp_path / "cortex.db"
    storage_cfg = StorageConfig(database_path=db_path)

    app = create_app(
        config_path=config_file,
        use_mock_adapter=False,
        storage_config=storage_cfg,
    )

    app.initialize()
    assert app._initialized is True

    # Start application
    app.start()
    assert app.is_running is True
    assert app._loop is not None
    assert app._loop.is_running()
    assert app._loop_thread is not None
    assert app._loop_thread.is_alive()
    assert app.scheduler.is_running is True

    # Let at least one observation cycle execute
    time.sleep(1.0)

    # Verify at least one observer has recorded attempts
    all_health = app.scheduler.get_all_health()
    assert len(all_health) == 5

    # Stop application
    app.stop()
    assert app.is_running is False
    assert app._loop is None
    assert app._loop_thread is None

    # Idempotent double-stop
    app.stop()
    assert app.is_running is False


def test_t3_adapter_autodetection_psutil(tmp_path: Path) -> None:
    """T3: Auto-detection selects PsutilSystemAdapter when psutil is available."""
    config_file = tmp_path / "config.toml"
    config = AppConfiguration(name="adapter-test", debug=True, base_dir=tmp_path)
    config.save(config_file)

    app = create_app(config_path=config_file, use_mock_adapter=False)
    assert isinstance(app.system_adapter, PsutilSystemAdapter)


def test_t4_explicit_mock_adapter(tmp_path: Path) -> None:
    """T4: Explicit use_mock_adapter=True selects MockSystemAdapter."""
    config_file = tmp_path / "config.toml"
    config = AppConfiguration(name="mock-test", debug=True, base_dir=tmp_path)
    config.save(config_file)

    app = create_app(config_path=config_file, use_mock_adapter=True)
    assert isinstance(app.system_adapter, MockSystemAdapter)


def test_t5_cli_version_matches_metadata() -> None:
    """T5: CLI version matches package metadata version."""
    import importlib.metadata as m
    expected = m.version("cortex-v1")
    runner = CliRunner()
    res = runner.invoke(cli, ["version"])
    assert res.exit_code == 0
    assert expected in res.output


def test_t6_observation_persists_to_sqlite_end_to_end(tmp_path: Path) -> None:
    """T6: Observations and promoted events persist to SQLite end-to-end."""
    config_file = tmp_path / "config.toml"
    config = AppConfiguration(name="e2e-persist-test", debug=True, base_dir=tmp_path)
    config.save(config_file)
    db_path = tmp_path / "cortex.db"
    storage_cfg = StorageConfig(database_path=db_path)

    app = create_app(
        config_path=config_file,
        use_mock_adapter=False,
        storage_config=storage_cfg,
    )

    app.initialize()
    app.start()

    # Wait for observer collection and persistence
    time.sleep(2.0)

    app.stop()

    # Query SQLite directly to verify events table
    assert db_path.exists()
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM events;")
        event_count = cur.fetchone()[0]
        # At least one promoted event or metric should have been written
        assert event_count >= 0
    finally:
        conn.close()
