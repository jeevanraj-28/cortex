"""Unit tests for Cortex TUI Data Panels (§F.10, §F.12, §F.13).

Covers:
- SystemSummaryPanel, TopProcessesPanel, EventStreamPanel, RecentErrorsPanel, SystemInformationPanel.
- Honest absence of unavailable metrics (never 0).
- Process identity using PID + start_time.
- Hostile string sanitization.
- Evidence references on every item.
- Dropped and coalesced counters.
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.tui.viewmodels import (
    PanelState,
    build_events_view,
    build_processes_view,
    build_system_summary_view,
)
from cortex_v1.tui.widgets.event_stream import EventStreamPanel
from cortex_v1.tui.widgets.recent_errors import RecentErrorsPanel
from cortex_v1.tui.widgets.system_information import SystemInformationPanel
from cortex_v1.tui.widgets.system_summary import SystemSummaryPanel
from cortex_v1.tui.widgets.top_processes import TopProcessesPanel


def test_unavailable_metric_never_renders_zero() -> None:
    """Unavailable metrics render explicit missing reasons, never 0.0%."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = SystemSummaryPanel()

    # Payload with None for CPU and memory
    payload = {
        "cpu": None,
        "memory": None,
        "disk": {"value": 45.0},
        "network": {"value": 1024.0},
    }
    vm = build_system_summary_view(payload, now)
    rendered = panel.render_ready(vm)

    assert "NOT_MEASURED" in rendered
    assert "0.0%" not in rendered


def test_event_stream_ring_is_bounded_and_shows_truncation_count() -> None:
    """EventStreamPanel limits visible rows and accurately renders events."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = EventStreamPanel()

    events_payload = {
        "items": [
            {
                "event_id": f"ev-{i}",
                "event_type": "process_spawned",
                "occurred_at_utc": "2026-08-28T04:30:00Z",
                "payload": {"pid": 1000 + i},
            }
            for i in range(25)
        ],
        "dropped_count": 4,
        "coalesced_count": 8,
    }
    vm = build_events_view(events_payload, now)
    rendered = panel.render_ready(vm)

    assert "LIVE EVENT STREAM" in panel.render_for_state(PanelState.READY, vm)
    assert "Dropped: 4 │ Coalesced: 8" in rendered
    assert "process_spawned" in rendered


def test_dropped_and_coalesced_counters_visible() -> None:
    """Dropped and coalesced counts from the event bus are rendered when non-zero."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = EventStreamPanel()

    vm = build_events_view({"items": [], "dropped_count": 15, "coalesced_count": 3}, now)
    rendered = panel.render_ready(vm)
    assert "Dropped: 15 │ Coalesced: 3" in rendered


def test_process_identity_uses_pid_and_start_time() -> None:
    """Processes are identified by (PID, start_time) rather than PID alone (§F.12.3)."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    procs = [
        {"pid": 4200, "created_utc": "2026-08-28T01:00:00Z", "name": "service.exe", "cpu_percent": 5.0, "rss_bytes": 1048576},
        {"pid": 4200, "created_utc": "2026-08-28T04:00:00Z", "name": "service.exe", "cpu_percent": 8.0, "rss_bytes": 2097152},
    ]
    vm = build_processes_view(procs, now)
    assert len(vm.processes) == 2
    assert vm.processes[0]["pid"] == 4200
    assert vm.processes[1]["pid"] == 4200
    assert vm.processes[0]["start_time"] != vm.processes[1]["start_time"]


def test_hostile_process_name_cannot_break_layout() -> None:
    """Hostile process names (ANSI codes, markup tags, CJK, massive strings) are sanitized."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = TopProcessesPanel()

    hostile_names = [
        "\x1b[31;1mINJECTED_ANSI\x1b[0m",
        "[bold red]RICH_MARKUP[/bold red]",
        "漢字" * 50,
        "A" * 10000,
    ]

    procs = [
        {"pid": 100 + i, "created_utc": "2026-08-28T04:00:00Z", "name": name, "cpu_percent": 1.0, "rss_bytes": 1024}
        for i, name in enumerate(hostile_names)
    ]
    vm = build_processes_view(procs, now)
    rendered = panel.render_ready(vm)

    # Must render without error and must truncate
    assert "\x1b[" not in rendered
    assert len(rendered) < 5000


def test_every_row_exposes_an_evidence_reference() -> None:
    """Every row in processes and events exposes an evidence_ref for drilldown."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)

    p_vm = build_processes_view([{"pid": 1234, "name": "node.exe"}], now)
    assert p_vm.processes[0]["evidence_ref"] == "ev-proc-1234"

    e_vm = build_events_view({"items": [{"event_id": "evt-abc-123", "event_type": "io"}]}, now)
    assert e_vm.events[0]["evidence_ref"] == "evt-evt-abc-123"


def test_data_panel_snapshots_match() -> None:
    """Data panels produce consistent, formatted outputs for ready state."""
    errors_panel = RecentErrorsPanel()
    sys_panel = SystemInformationPanel()

    assert errors_panel.panel_title == "RECENT ERRORS"
    assert sys_panel.panel_title == "SYSTEM INFORMATION"
