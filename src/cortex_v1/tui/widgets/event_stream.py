"""EventStreamPanel widget for Cortex TUI (§F.10, §F.12).
"""
from __future__ import annotations

import json
from typing import Any

from cortex_v1.tui.viewmodels import EventsViewModel
from cortex_v1.tui.widgets.base_panel import BasePanel

__all__ = ["EventStreamPanel"]


class EventStreamPanel(BasePanel):
    """Live Event Stream Panel with incremental updates and visible dropped counter."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(title="LIVE EVENT STREAM", id="panel-events", **kwargs)

    def render_ready(self, view: Any) -> str:
        if not isinstance(view, EventsViewModel):
            return super().render_ready(view)

        if not view.events:
            lines = ["[dim]No timeline events in covered window.[/dim]"]
            if view.dropped_count > 0 or view.coalesced_count > 0:
                lines.append(f"[dim]Dropped: {view.dropped_count} │ Coalesced: {view.coalesced_count}[/dim]")
            return "\n".join(lines)

        table_lines: list[str] = [
            f"[b]{'TIME':<10} {'TYPE':<20} {'DETAILS'}[/b]",
            "[dim]────────────────────────────────────────────────────────[/dim]",
        ]

        for e in view.events[:8]:
            t_str = str(e.get("occurred_at_utc", ""))[-8:]  # trailing time part
            ev_type = str(e.get("event_type", ""))[:18]
            payload = e.get("payload", {})
            p_str = json.dumps(payload) if isinstance(payload, dict) else str(payload)
            if len(p_str) > 30:
                p_str = p_str[:27] + "..."
            table_lines.append(f"{t_str:<10} {ev_type:<20} {p_str}")

        if view.dropped_count > 0 or view.coalesced_count > 0:
            table_lines.append(f"[dim]Dropped: {view.dropped_count} │ Coalesced: {view.coalesced_count}[/dim]")

        return "\n".join(table_lines)
