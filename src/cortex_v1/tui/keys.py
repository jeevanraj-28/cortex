"""Documented, non-colliding keymap registry for Cortex TUI (§F.12.3).
"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = ["KeyBinding", "KEYMAP", "get_keymap_help", "validate_keymap_uniqueness"]


@dataclass(frozen=True, slots=True)
class KeyBinding:
    key: str
    action: str
    description: str
    category: str


KEYMAP: list[KeyBinding] = [
    KeyBinding(key="q", action="quit", description="Quit Cortex TUI", category="Application"),
    KeyBinding(key="?", action="help", description="Show keybindings help", category="Application"),
    KeyBinding(key="escape", action="close_modal", description="Close active dialog or modal", category="Navigation"),
    KeyBinding(key="tab", action="focus_next", description="Cycle focus to next panel", category="Navigation"),
    KeyBinding(key="shift+tab", action="focus_previous", description="Cycle focus to previous panel", category="Navigation"),
    KeyBinding(key="up", action="cursor_up", description="Move selection up", category="Navigation"),
    KeyBinding(key="down", action="cursor_down", description="Move selection down", category="Navigation"),
    KeyBinding(key="k", action="cursor_up_vim", description="Move selection up (vim)", category="Navigation"),
    KeyBinding(key="j", action="cursor_down_vim", description="Move selection down (vim)", category="Navigation"),
    KeyBinding(key="1", action="nav_overview", description="Jump to Overview", category="Jump"),
    KeyBinding(key="2", action="nav_timeline", description="Jump to Timeline", category="Jump"),
    KeyBinding(key="3", action="nav_episodes", description="Jump to Episodes", category="Jump"),
    KeyBinding(key="4", action="nav_processes", description="Jump to Processes", category="Jump"),
    KeyBinding(key="5", action="nav_errors", description="Jump to Errors", category="Jump"),
    KeyBinding(key="6", action="nav_system", description="Jump to System Info", category="Jump"),
    KeyBinding(key="7", action="nav_self", description="Jump to Self Metrics", category="Jump"),
    KeyBinding(key="enter", action="inspect_evidence", description="Inspect evidence for selected item", category="Action"),
    KeyBinding(key="e", action="explain_selection", description="Explain selected item or scope", category="Action"),
    KeyBinding(key="r", action="refresh_focused", description="Force refresh active panel", category="Action"),
    KeyBinding(key="/", action="focus_palette", description="Focus command / filter palette", category="Action"),
]


def get_keymap_help() -> list[tuple[str, str, str]]:
    """Return list of (key, description, category) tuples."""
    return [(b.key, b.description, b.category) for b in KEYMAP]


def validate_keymap_uniqueness() -> bool:
    """Assert no key is bound more than once."""
    seen_keys: set[str] = set()
    for b in KEYMAP:
        if b.key in seen_keys:
            raise ValueError(f"Duplicate keybinding detected: {b.key}")
        seen_keys.add(b.key)
    return True
