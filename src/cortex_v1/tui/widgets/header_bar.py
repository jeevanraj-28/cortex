"""HeaderBar widget for Cortex TUI (§F.12.1).
"""
from __future__ import annotations

from typing import Any

from textual.widget import Widget
from textual.widgets import Static

from cortex_v1.tui.viewmodels import HeaderViewModel

__all__ = ["HeaderBar"]


class HeaderBar(Widget):
    """Fixed top header bar rendering daemon health, store status, and reasoning status."""

    DEFAULT_CSS = """
    HeaderBar {
        dock: top;
        height: 1;
        background: $primary-darken-3;
        color: $text;
        padding: 0 1;
    }
    """

    def __init__(
        self,
        view_model: HeaderViewModel | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.view_model: HeaderViewModel | None = view_model
        self._static = Static()

    def compose(self) -> Any:
        yield self._static

    def on_mount(self) -> None:
        self._render_view()

    def update_view(self, view_model: HeaderViewModel) -> None:
        self.view_model = view_model
        self._render_view()

    def _render_view(self) -> None:
        if self.view_model is None:
            self._static.update("cortex v1.0.0 │ daemon: [dim]CONNECTING[/dim] │ reasoning: OFFLINE (deterministic)")
            return

        daemon_col = "green" if self.view_model.daemon_status == "OK" else "red"
        store_col = "green" if self.view_model.storage_status == "OK" else "yellow"

        line = (
            f"[b]cortex 1.0.0[/b] │ "
            f"daemon: [{daemon_col}]{self.view_model.daemon_status}[/{daemon_col}] │ "
            f"store: [{store_col}]{self.view_model.storage_status}[/{store_col}] │ "
            f"retained: {self.view_model.retained_window} │ "
            f"reasoning: [cyan]{self.view_model.reasoning_status}[/cyan] │ "
            f"[dim]{self.view_model.now_utc}[/dim]"
        )
        self._static.update(line)
