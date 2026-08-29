"""CommandPrompt widget for Cortex TUI command palette (§F.15).
"""
from __future__ import annotations

from typing import Any

from textual.message import Message
from textual.widget import Widget
from textual.widgets import Input, Static

from cortex_v1.tui.palette_grammar import ParsedCommand, parse_palette_command

__all__ = ["CommandPrompt"]


class CommandPrompt(Widget):
    """Interactive command palette prompt strictly adhering to §F.15.2 grammar."""

    DEFAULT_CSS = """
    CommandPrompt {
        dock: bottom;
        height: auto;
        background: $panel;
        padding: 0 1;
    }
    CommandPrompt Input {
        width: 100%;
        border: none;
        background: transparent;
    }
    CommandPrompt #feedback {
        color: $error;
        height: auto;
    }
    """

    class CommandSubmitted(Message):
        """Event emitted when a valid command is submitted."""
        def __init__(self, parsed: ParsedCommand) -> None:
            super().__init__()
            self.parsed = parsed

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._input = Input(placeholder="Cortex> Type command (e.g. 'explain last 15m') or '?' for help")
        self._feedback = Static("", id="feedback")
        self._feedback.display = False

    def compose(self) -> Any:
        yield self._input
        yield self._feedback

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return

        parsed = parse_palette_command(text)
        if parsed.is_valid:
            self._feedback.display = False
            self._input.value = ""
            self.post_message(self.CommandSubmitted(parsed))
        else:
            self._feedback.update(f"[red]{parsed.error_message}[/red]")
            self._feedback.display = True

    def clear_feedback(self) -> None:
        self._feedback.display = False
        self._feedback.update("")
