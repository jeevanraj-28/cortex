"""Fixed-grammar command palette parser for Cortex TUI (§F.15).

Strict rules:
- Strictly implements §F.15.2 EBNF grammar.
- Zero model invocation, zero natural language interpretation, zero fuzzy matching.
- Unknown or invalid input returns structured `E_UNKNOWN_COMMAND` listing valid command forms.
- All input strings are sanitized against injections.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from cortex_v1.presentation.sanitize import sanitize_display

__all__ = ["CommandType", "ParsedCommand", "parse_palette_command", "VALID_GRAMMAR_HELP"]

_DURATION_RE = re.compile(r"^(\d+)([smh])$")
_ID_RE = re.compile(r"^[0-9a-zA-Z_-]{8,64}$")
_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?$")

VALID_GRAMMAR_HELP = """Valid commands:
  help | ?
  explain last <N><s|m|h> | explain from <ISO> to <ISO> | explain episode <id>
  timeline last <N><s|m|h> | timeline from <ISO> to <ISO>
  episode <id>
  actor <pid> [started <ISO>]
  filter type <event_type> | filter clear
  refresh [summary|processes|events|insights|assessment|errors|system|self]
  quit | exit"""


class CommandType:
    HELP = "help"
    EXPLAIN = "explain"
    TIMELINE = "timeline"
    EPISODE = "episode"
    ACTOR = "actor"
    FILTER = "filter"
    REFRESH = "refresh"
    QUIT = "quit"


@dataclass(frozen=True, slots=True)
class ParsedCommand:
    is_valid: bool
    command_type: str | None = None
    args: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None


def parse_palette_command(raw_text: str) -> ParsedCommand:
    """Parse a single command line against the fixed §F.15.2 grammar."""
    sanitized = sanitize_display(raw_text.strip(), max_cells=120)
    if not sanitized or sanitized == "P_UNPRINTABLE":
        return ParsedCommand(
            is_valid=False,
            error_code="E_UNKNOWN_COMMAND",
            error_message=f"Empty command.\n{VALID_GRAMMAR_HELP}",
        )

    tokens = sanitized.split()
    if not tokens:
        return ParsedCommand(
            is_valid=False,
            error_code="E_UNKNOWN_COMMAND",
            error_message=f"Empty command.\n{VALID_GRAMMAR_HELP}",
        )

    verb = tokens[0].lower()

    # 1. help
    if verb in ("help", "?"):
        if len(tokens) > 1:
            return _err(f"Unexpected arguments for 'help'.\n{VALID_GRAMMAR_HELP}")
        return ParsedCommand(is_valid=True, command_type=CommandType.HELP, args={})

    # 2. quit
    if verb in ("quit", "exit"):
        if len(tokens) > 1:
            return _err(f"Unexpected arguments for '{verb}'.\n{VALID_GRAMMAR_HELP}")
        return ParsedCommand(is_valid=True, command_type=CommandType.QUIT, args={})

    # 3. explain
    if verb == "explain":
        if len(tokens) < 2:
            return _err(f"Missing arguments for 'explain'.\n{VALID_GRAMMAR_HELP}")
        sub = tokens[1].lower()
        if sub == "last":
            if len(tokens) != 3:
                return _err(f"Usage: explain last <N><s|m|h>\n{VALID_GRAMMAR_HELP}")
            dur_match = _DURATION_RE.match(tokens[2])
            if not dur_match:
                return _err(f"Invalid duration '{tokens[2]}'. Expected format like 15m, 30s, 1h.\n{VALID_GRAMMAR_HELP}")
            count, unit = int(dur_match.group(1)), dur_match.group(2)
            seconds = count * (60 if unit == "m" else 3600 if unit == "h" else 1)
            if seconds > 3600:
                return _err("Duration for 'explain' exceeds maximum 1h (3600s).")
            return ParsedCommand(is_valid=True, command_type=CommandType.EXPLAIN, args={"mode": "last", "seconds": seconds})
        elif sub == "episode":
            if len(tokens) != 3:
                return _err(f"Usage: explain episode <id>\n{VALID_GRAMMAR_HELP}")
            if not _ID_RE.match(tokens[2]):
                return _err(f"Invalid episode ID format '{tokens[2]}'.")
            return ParsedCommand(is_valid=True, command_type=CommandType.EXPLAIN, args={"mode": "episode", "episode_id": tokens[2]})
        elif sub == "from":
            if len(tokens) != 5 or tokens[3].lower() != "to":
                return _err(f"Usage: explain from <ISO> to <ISO>\n{VALID_GRAMMAR_HELP}")
            start_iso, end_iso = tokens[2], tokens[4]
            if not _ISO_RE.match(start_iso) or not _ISO_RE.match(end_iso):
                return _err("Invalid ISO timestamp format.")
            return ParsedCommand(is_valid=True, command_type=CommandType.EXPLAIN, args={"mode": "range", "from": start_iso, "to": end_iso})
        else:
            return _err(f"Unknown explain option '{tokens[1]}'.\n{VALID_GRAMMAR_HELP}")

    # 4. timeline
    if verb == "timeline":
        if len(tokens) < 2:
            return _err(f"Missing arguments for 'timeline'.\n{VALID_GRAMMAR_HELP}")
        sub = tokens[1].lower()
        if sub == "last":
            if len(tokens) != 3:
                return _err(f"Usage: timeline last <N><s|m|h>\n{VALID_GRAMMAR_HELP}")
            dur_match = _DURATION_RE.match(tokens[2])
            if not dur_match:
                return _err(f"Invalid duration '{tokens[2]}'. Expected format like 15m, 30s, 1h.\n{VALID_GRAMMAR_HELP}")
            count, unit = int(dur_match.group(1)), dur_match.group(2)
            seconds = count * (60 if unit == "m" else 3600 if unit == "h" else 1)
            return ParsedCommand(is_valid=True, command_type=CommandType.TIMELINE, args={"mode": "last", "seconds": seconds})
        elif sub == "from":
            if len(tokens) != 5 or tokens[3].lower() != "to":
                return _err(f"Usage: timeline from <ISO> to <ISO>\n{VALID_GRAMMAR_HELP}")
            start_iso, end_iso = tokens[2], tokens[4]
            if not _ISO_RE.match(start_iso) or not _ISO_RE.match(end_iso):
                return _err("Invalid ISO timestamp format.")
            return ParsedCommand(is_valid=True, command_type=CommandType.TIMELINE, args={"mode": "range", "from": start_iso, "to": end_iso})
        else:
            return _err(f"Unknown timeline option '{tokens[1]}'.\n{VALID_GRAMMAR_HELP}")

    # 5. episode
    if verb == "episode":
        if len(tokens) != 2:
            return _err(f"Usage: episode <id>\n{VALID_GRAMMAR_HELP}")
        if not _ID_RE.match(tokens[1]):
            return _err(f"Invalid episode ID format '{tokens[1]}'.")
        return ParsedCommand(is_valid=True, command_type=CommandType.EPISODE, args={"episode_id": tokens[1]})

    # 6. actor
    if verb == "actor":
        if len(tokens) not in (2, 4):
            return _err(f"Usage: actor <pid> [started <ISO>]\n{VALID_GRAMMAR_HELP}")
        try:
            pid = int(tokens[1])
            if not (1 <= pid <= 4194304):
                return _err("PID out of valid range (1..4194304).")
        except ValueError:
            return _err(f"Invalid PID '{tokens[1]}'.")

        started_iso = None
        if len(tokens) == 4:
            if tokens[2].lower() != "started":
                return _err(f"Expected 'started' keyword.\n{VALID_GRAMMAR_HELP}")
            started_iso = tokens[3]
            if not _ISO_RE.match(started_iso):
                return _err("Invalid ISO timestamp format for 'started'.")

        return ParsedCommand(is_valid=True, command_type=CommandType.ACTOR, args={"pid": pid, "started": started_iso})

    # 7. filter
    if verb == "filter":
        if len(tokens) < 2:
            return _err(f"Usage: filter type <event_type> | filter clear\n{VALID_GRAMMAR_HELP}")
        sub = tokens[1].lower()
        if sub == "clear":
            if len(tokens) != 2:
                return _err(f"Usage: filter clear\n{VALID_GRAMMAR_HELP}")
            return ParsedCommand(is_valid=True, command_type=CommandType.FILTER, args={"action": "clear"})
        elif sub == "type":
            if len(tokens) != 3:
                return _err(f"Usage: filter type <event_type>\n{VALID_GRAMMAR_HELP}")
            return ParsedCommand(is_valid=True, command_type=CommandType.FILTER, args={"action": "type", "event_type": tokens[2]})
        else:
            return _err(f"Unknown filter option '{tokens[1]}'.\n{VALID_GRAMMAR_HELP}")

    # 8. refresh
    if verb == "refresh":
        if len(tokens) == 1:
            return ParsedCommand(is_valid=True, command_type=CommandType.REFRESH, args={"panel": None})
        elif len(tokens) == 2:
            panel = tokens[1].lower()
            valid_panels = {"summary", "processes", "events", "insights", "assessment", "errors", "system", "self"}
            if panel not in valid_panels:
                return _err(f"Unknown panel name '{tokens[1]}'. Valid panels: {', '.join(sorted(valid_panels))}")
            return ParsedCommand(is_valid=True, command_type=CommandType.REFRESH, args={"panel": panel})
        else:
            return _err(f"Usage: refresh [panel_name]\n{VALID_GRAMMAR_HELP}")

    # 9. Unknown command
    return _err(f"Unknown command '{sanitized}'.\n{VALID_GRAMMAR_HELP}")


def _err(msg: str) -> ParsedCommand:
    return ParsedCommand(
        is_valid=False,
        error_code="E_UNKNOWN_COMMAND",
        error_message=f"E_UNKNOWN_COMMAND: {msg}",
    )
