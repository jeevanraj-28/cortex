"""Collection-integrity test: every module under cortex_v1 must import cleanly."""

from __future__ import annotations

import importlib
import pkgutil

import pytest

import cortex_v1


def _discover_modules() -> list[str]:
    """Walk the cortex_v1 package and return all discoverable module names."""
    modules: list[str] = []
    for info in pkgutil.walk_packages(
        cortex_v1.__path__,
        prefix=cortex_v1.__name__ + ".",
    ):
        modules.append(info.name)
    return modules


_MODULES = _discover_modules()


def test_discovery_finds_modules() -> None:
    """Guard: the walk itself must find >0 modules, else the parametrize is vacuous."""
    assert len(_MODULES) > 0, (
        "pkgutil.walk_packages found zero modules under cortex_v1 — "
        "the walk is broken and would silently pass"
    )


@pytest.mark.parametrize("module_name", _MODULES, ids=lambda m: m)
def test_import_module(module_name: str) -> None:
    """Every discovered module must import without raising."""
    importlib.import_module(module_name)
