"""RecentErrorsPanel widget for Cortex TUI (§F.10, §F.12).
"""
from __future__ import annotations

from typing import Any

from cortex_v1.tui.viewmodels import ErrorsViewModel
from cortex_v1.tui.widgets.base_panel import BasePanel

__all__ = ["RecentErrorsPanel"]


class RecentErrorsPanel(BasePanel):
    """Recent Errors and Observer Health Panel."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(title="RECENT ERRORS", id="panel-errors", **kwargs)

    def render_ready(self, view: Any) -> str:
        if not isinstance(view, ErrorsViewModel):
            return super().render_ready(view)

        if not view.errors:
            return "[green]✓ All observer subsystems healthy.[/green]"

        lines: list[str] = [
            f"[b]{'OBSERVER':<12} {'STATE':<12} {'FAILURES':>8} {'CODE'}[/b]",
            "[dim]──────────────────────────────────────────────[/dim]",
        ]

        for err in view.errors:
            obs_id = str(err.get("id", ""))[:10]
            st = str(err.get("state", "DEGRADED"))[:10]
            fails = int(err.get("consecutive_failures", 0))
            code = str(err.get("last_error_code") or "E_OBSERVER_FAIL")
            lines.append(f"{obs_id:<12} [yellow]{st:<12}[/yellow] {fails:>8} {code}")

        return "\n".join(lines)
