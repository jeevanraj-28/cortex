"""AST import and architectural boundary lints for Cortex TUI (§F.11.1, §F.11.2).

Enforces:
- TUI never imports `sqlite3`, `psutil`, `core.storage`, `core.observers`, or `core.adapters`.
- TUI widgets never import blocking I/O symbols (`time.sleep`, `socket`, `urllib`).
- TUI widgets never read system clocks directly (`datetime.now`, `time.time`).
"""
from __future__ import annotations

import ast
from pathlib import Path

_TUI_ROOT = Path(__file__).parent.parent / "src" / "cortex_v1" / "tui"
_WIDGETS_ROOT = _TUI_ROOT / "widgets"

_FORBIDDEN_TUI_MODULES = {
    "sqlite3",
    "psutil",
    "cortex_v1.core.storage",
    "cortex_v1.core.observers",
    "cortex_v1.core.adapters",
}


def test_tui_imports_no_forbidden_module() -> None:
    """tui/** may only import client and presentation contracts; no store, observer, adapter, or psutil."""
    assert _TUI_ROOT.exists()
    for py_file in _TUI_ROOT.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for forbidden in _FORBIDDEN_TUI_MODULES:
                        assert not (alias.name == forbidden or alias.name.startswith(forbidden + ".")), (
                            f"{py_file.name} violates process boundary by importing forbidden module: {alias.name}"
                        )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for forbidden in _FORBIDDEN_TUI_MODULES:
                    assert not (mod == forbidden or mod.startswith(forbidden + ".")), (
                        f"{py_file.name} violates process boundary by importing from forbidden module: {mod}"
                    )


def test_no_blocking_io_symbol_reachable_from_widget() -> None:
    """Widget modules must not import blocking I/O symbols."""
    assert _WIDGETS_ROOT.exists()
    forbidden_symbols = {"urllib", "requests", "http.client", "socket"}
    for py_file in _WIDGETS_ROOT.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name not in forbidden_symbols, (
                        f"{py_file.name} directly imports blocking I/O symbol: {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert mod not in forbidden_symbols, (
                    f"{py_file.name} directly imports from blocking I/O module: {mod}"
                )


def test_widget_reads_no_clock() -> None:
    """Widget modules must receive time via view models, not read system clocks directly."""
    assert _WIDGETS_ROOT.exists()
    forbidden_calls = {
        ("datetime", "now"),
        ("datetime", "utcnow"),
        ("time", "time"),
        ("time", "monotonic"),
        ("time", "sleep"),
    }

    for py_file in _WIDGETS_ROOT.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    val = node.func.value
                    attr = node.func.attr
                    if isinstance(val, ast.Name):
                        assert (val.id, attr) not in forbidden_calls, (
                            f"{py_file.name} calls forbidden clock/sleep function: {val.id}.{attr}()"
                        )
