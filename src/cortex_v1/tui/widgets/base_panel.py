"""BasePanel widget implementing §F.13 7-state machine.

Strict rules:
- Subclasses/instances read ONLY from their injected view model.
- Zero network I/O, zero database handles, zero clocks.
- Strict rendering for all 7 states (LOADING, READY, PARTIAL, EMPTY, UNAVAILABLE, STALE, ERROR).
"""
from __future__ import annotations

from typing import Any

from textual.widget import Widget
from textual.widgets import Static

from cortex_v1.tui.viewmodels import PanelState

__all__ = ["BasePanel"]


class BasePanel(Widget):
    """Widget container enforcing §F.13 state rendering rules."""

    DEFAULT_CSS = """
    BasePanel {
        border: round $primary;
        height: 100%;
        padding: 0 1;
        overflow-y: auto;
    }
    BasePanel:focus {
        border: round $accent;
    }
    """

    def __init__(
        self,
        title: str,
        view_model: Any | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.panel_title = title
        self.view_model: Any | None = view_model
        self._content_static = Static()

    def compose(self) -> Any:
        yield self._content_static

    def on_mount(self) -> None:
        self._refresh_content()

    def update_view(self, view_model: Any) -> None:
        """Update view model and re-render."""
        self.view_model = view_model
        self._refresh_content()

    def _refresh_content(self) -> None:
        if self.view_model is None:
            self._content_static.update(f"[b]{self.panel_title}[/b]\n[dim]LOADING...[/dim]")
            return

        state = getattr(self.view_model, "panel_state", PanelState.READY)
        rendered = self.render_for_state(state, self.view_model)
        self._content_static.update(rendered)

    def render_for_state(self, state: PanelState, view: Any) -> str:
        """Render string per §F.13.2 required rendering rules."""
        title_line = f"[b]{getattr(view, 'title', self.panel_title)}[/b]"

        # 1. LOADING: S_LOADING + panel title, never any numbers
        if state == PanelState.LOADING:
            return f"{title_line}\n[dim]LOADING...[/dim]"

        # 2. READY: data + provenance
        if state == PanelState.READY:
            return f"{title_line}\n{self.render_ready(view)}"

        # 3. PARTIAL: data + +N more exact count + why
        if state == PanelState.PARTIAL:
            data_str = self.render_ready(view)
            tot = getattr(view, "total_count", 0)
            vis = getattr(view, "visible_count", 0)
            diff = max(0, tot - vis)
            return f"{title_line}\n{data_str}\n[yellow]+{diff} more (truncated)[/yellow]"

        # 4. EMPTY: searched range + retained window, never 0 as measurement
        if state == PanelState.EMPTY:
            sr = getattr(view, "searched_range", "searched range")
            rw = getattr(view, "retained_window", "retained window")
            return f"{title_line}\n[dim]EMPTY: no records matching {sr} inside {rw}[/dim]"

        # 5. UNAVAILABLE: MissingReason + elevation suggestion, never 0, --, or blank
        if state == PanelState.UNAVAILABLE:
            reason = getattr(view, "missing_reason", "NOT_MEASURED")
            return f"{title_line}\n[yellow]UNAVAILABLE: {reason} (requires elevation or capability probe)[/yellow]"

        # 6. STALE: last data + STALE with age in seconds, never a live indicator
        if state == PanelState.STALE:
            age = getattr(view, "age_seconds", 0.0)
            data_str = self.render_ready(view)
            return f"{title_line} [yellow]⚠ STALE ({age:.0f}s ago)[/yellow]\n{data_str}"

        # 7. ERROR: reason code + what user can do
        if state == PanelState.ERROR:
            err = getattr(view, "error_message", "UNKNOWN_ERROR")
            return f"{title_line}\n[red]ERROR: {err}[/red]\n[dim]Check daemon connectivity or permissions.[/dim]"

        return f"{title_line}\n[dim]UNKNOWN_STATE[/dim]"

    def render_ready(self, view: Any) -> str:
        """Default ready renderer; subclasses override for specific panel styling."""
        lines: list[str] = []
        if hasattr(view, "cpu_text"):
            lines.append(f"CPU: {view.cpu_text}  MEM: {view.memory_text}  DISK: {view.disk_text}  NET: {view.network_text}")
        if hasattr(view, "processes") and isinstance(view.processes, list):
            for p in view.processes[:5]:
                lines.append(f"• PID {p.get('pid', 0):<5} {p.get('name', ''):<15} CPU {p.get('cpu_percent', 0.0):>4.1f}%")
        if hasattr(view, "events") and isinstance(view.events, list):
            for e in view.events[:5]:
                lines.append(f"• {e.get('occurred_at_utc', '')}  {e.get('event_type', '')}")
        if hasattr(view, "hypothesis"):
            lines.append(f"HYPOTHESIS: {view.hypothesis}")
            lines.append(f"Confidence: {view.confidence_band}  Level: {view.epistemic_level}")
            lines.append(f"Evidence: {view.evidence_count} chips  Missing: {view.missing_count}")
        if hasattr(view, "recent_insights") and isinstance(view.recent_insights, list):
            for ins in view.recent_insights:
                lines.append(f"• {ins}")
        if hasattr(view, "capabilities") and isinstance(view.capabilities, list):
            for c in view.capabilities[:5]:
                lines.append(f"• {c.get('name', '')}: {c.get('status', '')}")
        if hasattr(view, "errors") and isinstance(view.errors, list):
            if not view.errors:
                lines.append("[green]No active observer errors.[/green]")
            for err in view.errors:
                lines.append(f"• {err.get('id', '')}: {err.get('state', '')}")
        if hasattr(view, "uptime_seconds"):
            lines.append(f"Uptime: {view.uptime_seconds}s  DB: {view.database_bytes} B  Drift: {view.scheduler_drift_ms:.1f}ms")

        return "\n".join(lines) if lines else "[dim]No items to display.[/dim]"
