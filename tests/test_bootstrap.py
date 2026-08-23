import json
from pathlib import Path

from click.testing import CliRunner

from cortex_v1.cli import cli
from cortex_v1.core.adapters import SystemAdapter
from cortex_v1.core.bootstrap import CortexApplication, create_app
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock
from cortex_v1.core.configuration import AppConfiguration
from cortex_v1.core.observers import (
    CpuObserver,
    DiskObserver,
    MemoryObserver,
    NetworkObserver,
    ProcessObserver,
)
from cortex_v1.core.sandbox import CapabilitySandbox
from cortex_v1.core.scheduler import ObservationScheduler


def test_create_app_bootstrap(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config = AppConfiguration(name="bootstrap-test", debug=True, base_dir=tmp_path)
    config.save(config_file)

    app = create_app(config_path=config_file, use_mock_adapter=True)
    assert isinstance(app, CortexApplication)
    assert app.config.name == "bootstrap-test"
    assert app.config.debug is True

    # Check DI container registrations
    assert app.container.has(AppConfiguration)
    assert app.container.has(CapabilitySandbox)
    assert app.container.has(SystemAdapter)
    assert app.container.has(CapabilityProbe)
    assert app.container.has(Clock)
    assert app.container.has(ObservationScheduler)
    assert app.container.has(CpuObserver)
    assert app.container.has(MemoryObserver)
    assert app.container.has(ProcessObserver)
    assert app.container.has(NetworkObserver)
    assert app.container.has(DiskObserver)

    # Test lifecycle
    app.initialize()
    assert app._initialized is True

    app.start()
    assert app.is_running is True

    app.stop()
    assert app.is_running is False

    app.shutdown()


def test_cli_version():
    runner = CliRunner()
    res = runner.invoke(cli, ["version"])
    assert res.exit_code == 0
    assert "Cortex v1.0.0" in res.output


def test_cli_doctor_human():
    runner = CliRunner()
    res = runner.invoke(cli, ["doctor"])
    assert res.exit_code == 0
    assert "Cortex Doctor" in res.output
    assert "system.cpu.read" in res.output
    assert "system.memory.read" in res.output


def test_cli_doctor_json():
    runner = CliRunner()
    res = runner.invoke(cli, ["doctor", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.output)
    assert "capabilities" in data
    assert "system.cpu.read" in data["capabilities"]
    assert data["status"] in ("healthy", "unhealthy")


def test_cli_status_human():
    runner = CliRunner()
    res = runner.invoke(cli, ["status"])
    assert res.exit_code == 0
    assert "Cortex v1.0 System Status" in res.output
    assert "Registered Observers:" in res.output


def test_cli_status_json():
    runner = CliRunner()
    res = runner.invoke(cli, ["status", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.output)
    assert "observers" in data
    assert "registered_observers_count" in data
    assert isinstance(data["observers"], dict)
