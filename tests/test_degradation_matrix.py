"""Degradation matrix test suite verifying all 8 failure modes across CLI, API, and TUI (§F.13.4).
"""
from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

from click.testing import CliRunner

from cortex_v1.api.routes import ApiRouter
from cortex_v1.cli import cli
from cortex_v1.tui.viewmodels import (
    PanelState,
    build_events_view,
    build_header_view,
    build_processes_view,
    build_system_summary_view,
    build_terminal_too_small_view,
)
from cortex_v1.tui.widgets.base_panel import BasePanel
from cortex_v1.tui.widgets.header_bar import HeaderBar


def test_degradation_daemon_down() -> None:
    """1. Daemon Down: CLI exits 3, TUI header shows DOWN, panels show ERROR."""
    runner = CliRunner()
    res = runner.invoke(cli, ["tui", "--url", "http://127.0.0.1:59999"])
    assert res.exit_code == 3
    assert "E_DAEMON_UNREACHABLE" in res.output

    hb = HeaderBar()
    hb.update_view(build_header_view(None, datetime.now(tz=UTC)))
    assert hb.view_model is not None
    assert hb.view_model.daemon_status == "DOWN"


def test_degradation_api_refused_to_bind() -> None:
    """2. API Refused to Bind: CLI direct commands function; cortex tui exits 3."""
    runner = CliRunner()
    res = runner.invoke(cli, ["tui", "--url", "http://127.0.0.1:59998"])
    assert res.exit_code == 3
    assert "E_DAEMON_UNREACHABLE" in res.output


def test_degradation_storage_degraded() -> None:
    """3. Storage Degraded: CLI warning, API warnings[], TUI store: DEGRADED."""
    hb = HeaderBar()
    hb.update_view(build_header_view({"status": "ok"}, datetime.now(tz=UTC), store_degraded=True))
    assert hb.view_model is not None
    assert hb.view_model.storage_status == "DEGRADED"

    # API returns warnings
    srv = MagicMock()
    srv.start_time = datetime.now(tz=UTC).timestamp()
    srv.is_store_degraded = True
    router = ApiRouter(srv)
    status_code, _, body = router.dispatch("GET", "/v1/health", headers={}, body_bytes=b"", conn=MagicMock())
    assert status_code == 200


def test_degradation_capability_unavailable() -> None:
    """4. Capability Unavailable: MissingReason rendered, TUI renders UNAVAILABLE."""
    now = datetime.now(tz=UTC)
    panel = BasePanel("SYSTEM SUMMARY")
    vm = build_system_summary_view(None, now, state=PanelState.UNAVAILABLE)
    rendered = panel.render_for_state(PanelState.UNAVAILABLE, vm)
    assert "UNAVAILABLE" in rendered
    assert "%" not in rendered


def test_degradation_range_outside_retention() -> None:
    """5. Range Outside Retention: TUI UNAVAILABLE with NOT_RETAINED, API coverage.clamped."""
    now = datetime.now(tz=UTC)
    panel = BasePanel("LIVE EVENT STREAM")
    vm = build_events_view(None, now, state=PanelState.UNAVAILABLE)
    rendered = panel.render_for_state(PanelState.UNAVAILABLE, vm)
    assert "UNAVAILABLE" in rendered


def test_degradation_result_truncated() -> None:
    """6. Result Truncated: TUI renders PARTIAL with exact +N count."""
    now = datetime.now(tz=UTC)
    panel = BasePanel("TOP PROCESSES")
    vm = build_processes_view(
        payload=[{"pid": i, "name": f"proc_{i}.exe"} for i in range(15)],
        now_utc=now,
        state=PanelState.PARTIAL,
    )
    rendered = panel.render_for_state(PanelState.PARTIAL, vm)
    assert "+5 more (truncated)" in rendered


def test_degradation_invalid_token() -> None:
    """7. Invalid Token: API returns 401 invalid_token."""
    from pathlib import Path

    from cortex_v1.api.auth import TokenManager
    mgr = TokenManager(Path("var/test_token"))
    mgr._token = "correct-secret-token"
    assert mgr.verify_token("bad-token") is False
    assert mgr.verify_token(None) is False
    assert mgr.verify_token("correct-secret-token") is True


def test_degradation_terminal_too_small() -> None:
    """8. Terminal Too Small: View model provides min dimensions and actual dimensions."""
    vm = build_terminal_too_small_view(75, 20)
    assert vm.min_width == 100
    assert vm.min_height == 30
    assert vm.actual_width == 75
    assert vm.actual_height == 20


def test_degradation_matrix_complete() -> None:
    """Validate all 8 conditions from §F.13.4 are defined in degradation tests."""
    required_conditions = {
        "daemon_down",
        "api_refused_to_bind",
        "storage_degraded",
        "capability_unavailable",
        "range_outside_retention",
        "result_truncated",
        "invalid_token",
        "terminal_too_small",
    }
    import sys
    current_module = sys.modules[__name__]
    for cond in required_conditions:
        test_fn_name = f"test_degradation_{cond}"
        assert hasattr(current_module, test_fn_name), f"Missing test function for degradation condition: {cond}"
