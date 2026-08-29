"""Verification tests for Phase 5 scaffolding, packages, configurations, and surface contracts (P5.0).
"""
from __future__ import annotations

import importlib
import tomllib
from pathlib import Path

from cortex_v1.core.configuration import (
    AppConfiguration,
)


def test_phase5_packages_import_cleanly() -> None:
    """All new Phase 5 packages and modules must import with zero errors."""
    modules_to_test = [
        "cortex_v1.reasoning",
        "cortex_v1.reasoning.contracts",
        "cortex_v1.reasoning.evidence",
        "cortex_v1.reasoning.prompt",
        "cortex_v1.reasoning.schema",
        "cortex_v1.reasoning.parser",
        "cortex_v1.reasoning.claims",
        "cortex_v1.reasoning.worker",
        "cortex_v1.reasoning.providers",
        "cortex_v1.recommendations",
        "cortex_v1.recommendations.contracts",
        "cortex_v1.recommendations.catalogue",
        "cortex_v1.recommendations.predicates",
        "cortex_v1.recommendations.generator",
        "cortex_v1.actions",
        "cortex_v1.actions.contracts",
        "cortex_v1.actions.registry",
        "cortex_v1.actions.policy",
        "cortex_v1.actions.approval",
        "cortex_v1.actions.executor",
        "cortex_v1.actions.audit",
        "cortex_v1.actions.handlers",
    ]

    for mod_name in modules_to_test:
        mod = importlib.import_module(mod_name)
        assert mod is not None
        # Verify TRUST: docstring header
        doc = getattr(mod, "__doc__", "")
        assert doc is not None and "TRUST:" in doc, f"Module {mod_name} is missing TRUST: line in docstring"


def test_phase5_configuration_defaults() -> None:
    """All Phase 5 configuration sections have correct defaults (§F.13)."""
    cfg = AppConfiguration.load()

    # [reasoning]
    assert cfg.reasoning.enabled is True
    assert cfg.reasoning.provider == "null"
    assert cfg.reasoning.max_items == 40
    assert cfg.reasoning.max_package_chars == 24000
    assert cfg.reasoning.max_field_chars == 240
    assert cfg.reasoning.timeout_seconds == 30
    assert cfg.reasoning.queue_maxsize == 4
    assert cfg.reasoning.max_attempts == 2

    # [model]
    assert cfg.model.endpoint == "http://127.0.0.1:11434"
    assert cfg.model.name == ""
    assert cfg.model.digest == ""
    assert cfg.model.seed == 7
    assert cfg.model.num_predict == 1024
    assert cfg.model.max_response_bytes == 262144

    # [recommendations]
    assert cfg.recommendations.enabled is True
    assert cfg.recommendations.max_results == 5
    assert cfg.recommendations.default_staleness_seconds == 3600

    # [actions]
    assert cfg.actions.enabled is False
    assert "investigate" in cfg.actions.permitted_risk_tiers
    assert "safe_diagnostic" in cfg.actions.permitted_risk_tiers
    assert cfg.actions.approval_ttl_seconds == 300
    assert cfg.actions.cooldown_seconds == 600
    assert cfg.actions.rate_limit_per_hour == 6
    assert cfg.actions.allow_api_approval is False
    assert cfg.actions.output_dir == "var/action_output"
    assert "local_operator" in cfg.actions.actor_allowlist


def test_phase5_pytest_markers_registered() -> None:
    """Pyproject.toml must declare reasoning, actions, redteam, and livemodel markers."""
    root = Path(__file__).parent.parent
    pyproject_path = root / "pyproject.toml"
    assert pyproject_path.exists()

    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    markers = data.get("tool", {}).get("pytest", {}).get("ini_options", {}).get("markers", [])
    marker_text = " ".join(markers)
    assert "reasoning:" in marker_text
    assert "actions:" in marker_text
    assert "redteam:" in marker_text
    assert "livemodel:" in marker_text


def test_phase4_surface_inventory_exists_and_references_valid_files() -> None:
    """docs/PHASE4_SURFACE.md exists and all source paths it mentions exist."""
    root = Path(__file__).parent.parent
    surface_file = root / "docs" / "PHASE4_SURFACE.md"
    assert surface_file.exists()

    content = surface_file.read_text(encoding="utf-8")
    assert "Presentation & Epistemic Contracts" in content
    assert "EpistemicLevel" in content

    # Check key files mentioned in the surface doc
    key_files = [
        "src/cortex_v1/presentation/contracts.py",
        "src/cortex_v1/presentation/epistemics.py",
        "src/cortex_v1/core/timeline/contracts.py",
        "src/cortex_v1/core/storage/contracts.py",
        "src/cortex_v1/core/clock.py",
        "src/cortex_v1/api/routes.py",
        "src/cortex_v1/tui/app.py",
    ]
    for rel_path in key_files:
        assert (root / rel_path).exists(), f"Surface file mentions non-existent path: {rel_path}"
