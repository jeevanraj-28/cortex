"""Deterministic snapshot tests for Cortex TUI Shell (§F.16.4).
"""
from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from cortex_v1.api.routes import ApiRouter
from cortex_v1.client.api_client import CortexClient
from cortex_v1.client.fake_transport import FakeTransport
from cortex_v1.tui.app import CortexApp


def _capture_snapshot_state(app: CortexApp) -> str:
    snap_lines = [
        "=== CORTEX TUI SNAPSHOT (120x40) ===",
        f"HEADER: daemon={app.header_bar.view_model.daemon_status if app.header_bar.view_model else None}, "
        f"store={app.header_bar.view_model.storage_status if app.header_bar.view_model else None}, "
        f"reasoning={app.header_bar.view_model.reasoning_status if app.header_bar.view_model else None}",
        f"NAV: active_index={app.nav_sidebar.view_model.active_index if app.nav_sidebar.view_model else None}",
        f"SUMMARY: state={app.p_summary.view_model.panel_state.value if app.p_summary.view_model else None}",
        f"PROCESSES: state={app.p_processes.view_model.panel_state.value if app.p_processes.view_model else None}",
        f"EVENTS: state={app.p_events.view_model.panel_state.value if app.p_events.view_model else None}",
        f"INSIGHTS: state={app.p_insights.view_model.panel_state.value if app.p_insights.view_model else None}",
        f"ASSESSMENT: state={app.p_assessment.view_model.panel_state.value if app.p_assessment.view_model else None}",
        f"ERRORS: state={app.p_errors_system.view_model.panel_state.value if app.p_errors_system.view_model else None}",
        "=== END SNAPSHOT ===",
    ]
    return "\n".join(snap_lines) + "\n"


@pytest.mark.asyncio
async def test_shell_snapshot_matches() -> None:
    """TUI shell correctly initializes all panels into READY state under FakeTransport."""
    fixed_now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    srv = MagicMock()
    srv.start_time = fixed_now.timestamp() - 120
    router = ApiRouter(srv)
    transport = FakeTransport(router=router)
    client = CortexClient(transport=transport)

    app = CortexApp(client=client)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        snap = _capture_snapshot_state(app)
        assert "HEADER: daemon=OK, store=OK, reasoning=OFFLINE (deterministic)" in snap
        assert "NAV: active_index=1" in snap
        assert "SUMMARY: state=READY" in snap
        assert "PROCESSES: state=READY" in snap
        assert "EVENTS: state=READY" in snap
        assert "INSIGHTS: state=READY" in snap
        assert "ASSESSMENT: state=READY" in snap
        assert "ERRORS: state=READY" in snap


@pytest.mark.asyncio
async def test_snapshot_is_stable_across_two_runs() -> None:
    """Two identical runs produce byte-identical snapshot output."""
    fixed_now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    srv = MagicMock()
    srv.start_time = fixed_now.timestamp() - 120
    router = ApiRouter(srv)
    transport = FakeTransport(router=router)
    client = CortexClient(transport=transport)

    app1 = CortexApp(client=client)
    async with app1.run_test(size=(120, 40)) as pilot1:
        await pilot1.pause()
        snap1 = _capture_snapshot_state(app1)

    app2 = CortexApp(client=client)
    async with app2.run_test(size=(120, 40)) as pilot2:
        await pilot2.pause()
        snap2 = _capture_snapshot_state(app2)

    assert snap1 == snap2
