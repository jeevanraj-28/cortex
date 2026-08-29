"""TopProcessesPanel widget for Cortex TUI (§F.10, §F.12).
"""
from __future__ import annotations

from typing import Any

from cortex_v1.tui.viewmodels import ProcessesViewModel
from cortex_v1.tui.widgets.base_panel import BasePanel

__all__ = ["TopProcessesPanel"]


def _format_rss(rss_bytes: int) -> str:
    if rss_bytes >= 1024 * 1024 * 1024:
        return f"{rss_bytes / (1024 * 1024 * 1024):.1f} GiB"
    return f"{rss_bytes / (1024 * 1024):.1f} MiB"


class TopProcessesPanel(BasePanel):
    """Top Processes Panel tracking (PID, start_time) identity and bounded rows."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(title="TOP PROCESSES", id="panel-processes", **kwargs)

    def render_ready(self, view: Any) -> str:
        if not isinstance(view, ProcessesViewModel):
            return super().render_ready(view)

        if not view.processes:
            return "[dim]No active processes recorded.[/dim]"

        lines: list[str] = [
            f"[b]{'PID':<6} {'START':<12} {'NAME':<16} {'CPU%':>6} {'RSS':>10}[/b]",
            "[dim]───────────────────────────────────────────────[/dim]",
        ]

        for p in view.processes[:10]:
            pid = p.get("pid", 0)
            start = str(p.get("start_time", ""))[-8:]  # trailing time part
            name = p.get("name", "")[:15]
            cpu = p.get("cpu_percent", 0.0)
            rss = _format_rss(int(p.get("rss_bytes", 0)))
            lines.append(f"{pid:<6} {start:<12} {name:<16} {cpu:>5.1f}% {rss:>10}")

        if view.total_count > view.visible_count:
            diff = view.total_count - view.visible_count
            lines.append(f"[yellow]+{diff} more processes (truncated)[/yellow]")

        return "\n".join(lines)
