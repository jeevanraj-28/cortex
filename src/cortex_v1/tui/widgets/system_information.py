"""SystemInformationPanel widget for Cortex TUI (§F.10, §F.12).
"""
from __future__ import annotations

from typing import Any

from cortex_v1.tui.viewmodels import SystemInfoViewModel
from cortex_v1.tui.widgets.base_panel import BasePanel

__all__ = ["SystemInformationPanel"]


class SystemInformationPanel(BasePanel):
    """System Information and Capability Status Panel."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(title="SYSTEM INFORMATION", id="panel-system", **kwargs)

    def render_ready(self, view: Any) -> str:
        if not isinstance(view, SystemInfoViewModel):
            return super().render_ready(view)

        if not view.capabilities:
            return "[dim]No capabilities probed yet.[/dim]"

        lines: list[str] = [
            f"[b]{'CAPABILITY':<20} {'STATUS':<14} {'ELEVATION'}[/b]",
            "[dim]──────────────────────────────────────────────[/dim]",
        ]

        for cap in view.capabilities[:6]:
            name = str(cap.get("name", ""))[:18]
            st = str(cap.get("status", "not probed"))
            col = "green" if st == "AVAILABLE" else "yellow"
            req_elev = "required" if cap.get("requires_elevation") else "standard"
            lines.append(f"{name:<20} [{col}]{st:<14}[/{col}] {req_elev}")

        return "\n".join(lines)
