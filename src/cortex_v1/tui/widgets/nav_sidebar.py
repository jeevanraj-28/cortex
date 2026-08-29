"""NavSidebar widget for Cortex TUI (§F.12.1).
"""
from __future__ import annotations

from typing import Any

from textual.widget import Widget
from textual.widgets import Static

from cortex_v1.tui.viewmodels import NavViewModel

__all__ = ["NavSidebar"]


class NavSidebar(Widget):
    """Sidebar rendering 7 section buttons with active status."""

    DEFAULT_CSS = """
    NavSidebar {
        dock: left;
        width: 18;
        background: $surface;
        border-right: solid $primary;
        padding: 1 1;
    }
    """

    def __init__(
        self,
        view_model: NavViewModel | None = None,
        *,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.view_model: NavViewModel | None = view_model
        self._static = Static()

    def compose(self) -> Any:
        yield self._static

    def on_mount(self) -> None:
        self._render_view()

    def update_view(self, view_model: NavViewModel) -> None:
        self.view_model = view_model
        self._render_view()

    def _render_view(self) -> None:
        if self.view_model is None:
            self._static.update("[b]NAVIGATION[/b]\n[dim]Loading...[/dim]")
            return

        lines = ["[b]NAVIGATION[/b]", ""]
        for idx, label, is_active in self.view_model.items:
            if is_active:
                lines.append(f"[reverse][b] [{idx}] {label:<10} [/b][/reverse]")
            else:
                lines.append(f" [dim][{idx}][/dim] {label}")

        self._static.update("\n".join(lines))
