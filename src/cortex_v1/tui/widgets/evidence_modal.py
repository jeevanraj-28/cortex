"""EvidenceModal drill-down screen for Cortex TUI (§F.14.4).
"""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Static

__all__ = ["EvidenceModal"]


class EvidenceModal(ModalScreen[None]):
    """Modal screen displaying backing evidence references for claims or chips."""

    DEFAULT_CSS = """
    EvidenceModal {
        align: center middle;
    }
    #modal-container {
        width: 80%;
        height: 70%;
        border: thick $primary;
        background: $surface;
        padding: 1 2;
    }
    #modal-title {
        text-style: bold;
        padding-bottom: 1;
    }
    #modal-table {
        height: 1fr;
    }
    #close-btn {
        dock: bottom;
        width: 100%;
        margin-top: 1;
    }
    """

    BINDINGS = [
        Binding("escape", "dismiss", "Close", show=True),
        Binding("q", "dismiss", "Close", show=False),
    ]

    def __init__(
        self,
        title: str = "EVIDENCE DRILL-DOWN",
        references: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.modal_title = title
        self.references: list[dict[str, Any]] = references or []

    def compose(self) -> ComposeResult:
        with Container(id="modal-container"):
            yield Static(f"[b]{self.modal_title}[/b]", id="modal-title")
            table: DataTable[Any] = DataTable(id="modal-table")
            table.add_columns("KIND", "ID", "OCCURRED AT", "RESOLUTION", "DETAILS / REASON")
            yield table
            yield Button("Close (Esc)", id="close-btn", variant="primary")

    def on_mount(self) -> None:
        table: DataTable[Any] = self.query_one(DataTable)
        for ref in self.references:
            kind = str(ref.get("kind", "ref")).upper()
            ref_id = str(ref.get("id", ""))
            occurred = str(ref.get("occurred_at_utc", ""))
            res = str(ref.get("resolution", "resolved"))
            reason = str(ref.get("unresolved_reason") or ref.get("details") or "")

            res_col = "green" if res == "resolved" else "yellow" if res == "pruned_by_retention" else "red"
            table.add_row(kind, ref_id, occurred, f"[{res_col}]{res}[/{res_col}]", reason)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss()
