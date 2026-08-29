"""Unit tests for Cortex TUI Shell, Keymaps, HeaderBar, and CLI launcher (§F.11, §F.12).
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime
from unittest.mock import patch

from click.testing import CliRunner

from cortex_v1.cli import cli
from cortex_v1.tui.keys import KEYMAP, get_keymap_help, validate_keymap_uniqueness
from cortex_v1.tui.viewmodels import build_header_view, build_terminal_too_small_view
from cortex_v1.tui.widgets.header_bar import HeaderBar


def test_keymap_documented_and_unique() -> None:
    """Validate all keybindings in KEYMAP are unique and documented."""
    assert validate_keymap_uniqueness() is True
    help_list = get_keymap_help()
    assert len(help_list) == len(KEYMAP)
    keys = [item[0] for item in help_list]
    assert "q" in keys
    assert "?" in keys
    assert "1" in keys
    assert "7" in keys


def test_tui_command_without_textual_exits_7() -> None:
    """cortex tui exits code 7 if textual import fails."""
    runner = CliRunner()
    with patch.dict(sys.modules, {"textual": None}):
        res = runner.invoke(cli, ["tui"])
        assert res.exit_code == 7
        assert "E_TUI_EXTRA_MISSING" in res.output


def test_tui_command_with_unreachable_daemon_exits_3() -> None:
    """cortex tui exits code 3 if daemon is unreachable."""
    runner = CliRunner()
    res = runner.invoke(cli, ["tui", "--url", "http://127.0.0.1:59999"])
    assert res.exit_code == 3
    assert "E_DAEMON_UNREACHABLE" in res.output


def test_terminal_too_small_state() -> None:
    """build_terminal_too_small_view encapsulates min dimensions 100x30."""
    vm = build_terminal_too_small_view(80, 24)
    assert vm.min_width == 100
    assert vm.min_height == 30
    assert vm.actual_width == 80
    assert vm.actual_height == 24


def test_header_bar_renders_offline_reasoning() -> None:
    """HeaderBar permanently renders OFFLINE (deterministic) per §F.14."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    hb = HeaderBar()
    vm = build_header_view(health_data={"status": "ok"}, now_utc=now, store_degraded=False)
    hb.update_view(vm)

    assert hb.view_model is not None
    assert "OFFLINE (deterministic)" in hb.view_model.reasoning_status
    assert hb.view_model.daemon_status == "OK"
    assert hb.view_model.storage_status == "OK"
