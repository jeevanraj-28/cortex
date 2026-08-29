"""SystemSummaryPanel widget for Cortex TUI (§F.10, §F.12).
"""
from __future__ import annotations

from typing import Any

from cortex_v1.tui.viewmodels import SystemSummaryViewModel
from cortex_v1.tui.widgets.base_panel import BasePanel

__all__ = ["SystemSummaryPanel"]


class SystemSummaryPanel(BasePanel):
    """Live System Summary Panel with deterministic sparkline and explicit missing state."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(title="SYSTEM SUMMARY", id="panel-summary", **kwargs)

    def render_ready(self, view: Any) -> str:
        if not isinstance(view, SystemSummaryViewModel):
            return super().render_ready(view)

        lines: list[str] = [
            f"CPU:     [b]{view.cpu_text}[/b]  [cyan]{view.cpu_sparkline}[/cyan]",
            f"Memory:  [b]{view.memory_text}[/b]",
            f"Disk:    [b]{view.disk_text}[/b]",
            f"Network: [b]{view.network_text}[/b]",
        ]

        if view.missing_reason:
            lines.append(f"[yellow]Note: {view.missing_reason}[/yellow]")

        return "\n".join(lines)
