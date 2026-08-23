"""Phase 4 scaffolding tests (§E P4.0).

Verifies:
1. New packages (`presentation`, `api`, `client`, `tui`) import cleanly.
2. Markers (`api`, `tui`, `snapshot`, `bench`) are registered in `pyproject.toml`.
3. Configuration sections (`[api]`, `[tui]`, `[explanation]`, `[export]`) have exact §F.17 defaults.
4. Pre-existing Phase 1–3 configuration keys remain unchanged.
"""
from __future__ import annotations

import importlib
import tomllib
from pathlib import Path

from cortex_v1.core.configuration import (
    ApiConfig,
    AppConfiguration,
    ExplanationConfig,
    ExportConfig,
    TuiConfig,
)


def test_new_packages_import_cleanly() -> None:
    """Ensure all Phase 4 package directories are valid, importable Python packages."""
    for pkg in [
        "cortex_v1.presentation",
        "cortex_v1.api",
        "cortex_v1.client",
        "cortex_v1.tui",
    ]:
        mod = importlib.import_module(pkg)
        assert mod is not None


def test_markers_registered() -> None:
    """Ensure pytest markers for Phase 4 are registered in pyproject.toml."""
    pyproject_path = Path(__file__).resolve().parent.parent / "pyproject.toml"
    assert pyproject_path.exists()

    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    markers = data.get("tool", {}).get("pytest", {}).get("ini_options", {}).get("markers", [])
    marker_str = " ".join(markers)

    for req_marker in ["api:", "tui:", "snapshot:", "bench:"]:
        assert req_marker in marker_str, f"Marker '{req_marker}' missing from pyproject.toml"

    # Verify tui extra in optional-dependencies
    opt_deps = data.get("project", {}).get("optional-dependencies", {})
    assert "tui" in opt_deps, "'tui' optional dependency missing from pyproject.toml"
    assert any("textual" in dep for dep in opt_deps["tui"])


def test_config_sections_have_documented_defaults() -> None:
    """Verify ApiConfig, TuiConfig, ExplanationConfig, ExportConfig default values."""
    api = ApiConfig()
    assert api.enabled is True
    assert api.host == "127.0.0.1"
    assert api.port == 8787
    assert api.allow_non_loopback is False
    assert api.token_path == "var/api_token"
    assert api.max_workers == 4
    assert api.read_wait_ms == 250
    assert api.max_range_seconds == 86400
    assert api.max_limit == 500
    assert api.request_timeout_seconds == 10
    assert api.shutdown_timeout_seconds == 5

    tui = TuiConfig()
    assert tui.url == "http://127.0.0.1:8787"
    assert tui.client_timeout_seconds == 3
    assert tui.stale_after_seconds == 15
    assert tui.event_ring_size == 500
    assert tui.min_cols == 100
    assert tui.min_rows == 30

    explanation = ExplanationConfig()
    assert explanation.max_range_seconds == 3600
    assert explanation.context_padding_seconds == 60
    assert explanation.max_events == 500
    assert explanation.max_correlations == 10
    assert explanation.min_correlation_score == 4
    assert explanation.recurrence_lookback_seconds == 604800

    export = ExportConfig()
    assert export.max_range_seconds == 86400
    assert export.redact_command_lines is True


def test_existing_config_keys_unchanged() -> None:
    """Verify that AppConfiguration retains all Phase 1-3 defaults and keys."""
    app_cfg = AppConfiguration()
    assert app_cfg.name == "cortex-v1"
    assert app_cfg.version == "1.0.0"
    assert app_cfg.environment == "production"
    assert app_cfg.debug is False
    assert app_cfg.enable_timeline is True
    assert app_cfg.enable_episode_manager is True
    assert app_cfg.enable_plugin_loading is True
    assert app_cfg.capability_sandboxing is True
    assert app_cfg.default_sampling_interval == 1.0
    assert app_cfg.max_episode_duration == 3600
    assert app_cfg.storage is not None
    assert app_cfg.retention is not None

    # Check that Phase 4 sections are attached
    assert isinstance(app_cfg.api, ApiConfig)
    assert isinstance(app_cfg.tui, TuiConfig)
    assert isinstance(app_cfg.explanation, ExplanationConfig)
    assert isinstance(app_cfg.export, ExportConfig)
