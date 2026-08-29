"""InsightsPanel widget for Cortex TUI (§F.14).
"""
from __future__ import annotations

from typing import Any

from cortex_v1.tui.viewmodels import InsightsViewModel
from cortex_v1.tui.widgets.base_panel import BasePanel

__all__ = ["InsightsPanel"]


class InsightsPanel(BasePanel):
    """Cortex Insights panel displaying detections and episodes with epistemic badges."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(title="CORTEX INSIGHTS", id="panel-insights", **kwargs)

    def render_ready(self, view: Any) -> str:
        if not isinstance(view, InsightsViewModel):
            return super().render_ready(view)

        if view.detections_count == 0 and view.episodes_count == 0:
            return "[dim]No active detections or correlated episodes in window.[/dim]"

        lines: list[str] = [
            f"[b]Detections: {view.detections_count} │ Episodes: {view.episodes_count}[/b]",
            "[dim]──────────────────────────────────────────────[/dim]",
        ]

        for item in view.recent_insights[:4]:
            lines.append(f"◇ [cyan]{item}[/cyan]")

        return "\n".join(lines)
