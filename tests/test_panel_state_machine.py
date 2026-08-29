"""Unit tests for §F.13 Panel State Machine and rendering rules.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.tui.viewmodels import (
    PanelState,
    build_events_view,
    build_processes_view,
    build_stale_view,
    build_system_summary_view,
)
from cortex_v1.tui.widgets.base_panel import BasePanel


@pytest.mark.parametrize("state", [
    PanelState.LOADING,
    PanelState.READY,
    PanelState.PARTIAL,
    PanelState.EMPTY,
    PanelState.UNAVAILABLE,
    PanelState.STALE,
    PanelState.ERROR,
])
def test_panel_renders_all_seven_states(state: PanelState) -> None:
    """BasePanel produces non-empty rendering for all 7 states without fabrications."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = BasePanel("SYSTEM SUMMARY")
    vm = build_system_summary_view(
        payload={"cpu": {"value": 20.0}, "memory": {"value": 50.0}, "disk": {"value": 70.0}, "network": {"value": 100.0}},
        now_utc=now,
        state=state,
        age_seconds=12.0,
    )
    rendered = panel.render_for_state(state, vm)
    assert len(rendered) > 0
    assert "SYSTEM SUMMARY" in rendered

    if state == PanelState.LOADING:
        assert "LOADING..." in rendered
        assert "%" not in rendered  # Never renders numbers in LOADING

    elif state == PanelState.READY:
        assert "20.0%" in rendered

    elif state == PanelState.PARTIAL:
        assert "more (truncated)" in rendered

    elif state == PanelState.EMPTY:
        assert "EMPTY:" in rendered
        assert "no records matching" in rendered

    elif state == PanelState.UNAVAILABLE:
        assert "UNAVAILABLE:" in rendered

    elif state == PanelState.STALE:
        assert "STALE" in rendered
        assert "12s ago" in rendered

    elif state == PanelState.ERROR:
        assert "ERROR:" in rendered


def test_stale_state_shows_age_and_is_visually_distinct() -> None:
    """STALE state explicitly includes elapsed age and warning indicator."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = BasePanel("TOP PROCESSES")
    vm = build_processes_view(
        payload=[{"pid": 100, "name": "worker.exe", "cpu_percent": 15.0, "rss_bytes": 1024}],
        now_utc=now,
        state=PanelState.READY,
    )
    stale_vm = build_stale_view(vm, age_seconds=25.0)
    rendered = panel.render_for_state(PanelState.STALE, stale_vm)

    assert "STALE" in rendered
    assert "25s ago" in rendered
    assert "worker.exe" in rendered


def test_empty_vs_unavailable_distinction() -> None:
    """EMPTY and UNAVAILABLE must produce completely different text."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = BasePanel("LIVE EVENT STREAM")
    vm_empty = build_events_view(
        payload={"items": []},
        now_utc=now,
        state=PanelState.EMPTY,
    )
    vm_unavail = build_events_view(
        payload=None,
        now_utc=now,
        state=PanelState.UNAVAILABLE,
    )

    rendered_empty = panel.render_for_state(PanelState.EMPTY, vm_empty)
    rendered_unavail = panel.render_for_state(PanelState.UNAVAILABLE, vm_unavail)

    assert rendered_empty != rendered_unavail
    assert "EMPTY" in rendered_empty
    assert "UNAVAILABLE" in rendered_unavail
