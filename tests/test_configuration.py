from pathlib import Path

import pytest

from cortex_v1.core.configuration import AppConfiguration


def test_default_configuration():
    config = AppConfiguration()
    assert config.name == "cortex-v1"
    assert config.version == "1.0.0"
    assert config.environment == "production"
    assert config.debug is False
    assert config.enable_timeline is True
    assert config.enable_episode_manager is True
    assert config.enable_plugin_loading is True
    assert config.capability_sandboxing is True
    assert config.default_sampling_interval == 1.0
    assert config.max_episode_duration == 3600


def test_configuration_validation():
    with pytest.raises(ValueError, match="default_sampling_interval"):
        AppConfiguration(default_sampling_interval=-1.0).validate()

    with pytest.raises(ValueError, match="max_episode_duration"):
        AppConfiguration(max_episode_duration=0).validate()


def test_configuration_save_and_load(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config = AppConfiguration(
        name="custom-cortex",
        debug=True,
        environment="staging",
        default_sampling_interval=2.5,
    )
    config.save(config_file)

    assert config_file.exists()

    loaded = AppConfiguration.load(config_file)
    assert loaded.name == "custom-cortex"
    assert loaded.debug is True
    assert loaded.environment == "staging"
    assert loaded.default_sampling_interval == 2.5


def test_environment_variable_overrides(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CORTEX_DEBUG", "1")
    monkeypatch.setenv("CORTEX_ENVIRONMENT", "development")
    data_dir = tmp_path / "custom_data"
    monkeypatch.setenv("CORTEX_DATA_DIR", str(data_dir))

    config = AppConfiguration.load(tmp_path / "non_existent.toml")
    assert config.debug is True
    assert config.environment == "development"
    assert config.data_dir == data_dir


def test_ensure_directories(tmp_path: Path):
    config = AppConfiguration(
        data_dir=tmp_path / "data_test",
        logs_dir=tmp_path / "logs_test",
    )
    assert not config.data_dir.exists()
    assert not config.logs_dir.exists()

    config.ensure_directories()
    assert config.data_dir.exists()
    assert config.logs_dir.exists()
