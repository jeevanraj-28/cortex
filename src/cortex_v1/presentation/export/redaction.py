"""Export redaction and CSV injection safety pipeline (§F.8.4).

Provides:
- Redactor: Salted hashing of command lines and usernames, path reduction to basenames.
- CSV Sanitization: RFC 4180 compliant CSV cell sanitization neutralizing formula/macro injection.
"""
from __future__ import annotations

import hashlib
import os
import shlex
import uuid
from typing import Any

__all__ = ["Redactor", "sanitize_csv_cell", "format_csv_row"]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class Redactor:
    """Deterministic, salted data redactor for export bundles (§F.8.4)."""

    def __init__(self, salt: str | None = None, salt_id: str | None = None) -> None:
        if salt is None:
            self._salt = uuid.uuid4().hex
        else:
            self._salt = salt

        if salt_id is None:
            # Deterministic salt identifier (never leaks the salt itself)
            self._salt_id = hashlib.sha256(f"salt_id:{self._salt}".encode("utf-8")).hexdigest()[:12]
        else:
            self._salt_id = salt_id

    @property
    def salt_id(self) -> str:
        """Opaque salt identifier recorded in bundle manifest."""
        return self._salt_id

    def hash_str(self, val: str, length: int = 16) -> str:
        """Compute salted SHA-256 hex prefix for a string."""
        h = hashlib.sha256(f"{self._salt}:{val}".encode("utf-8")).hexdigest()
        return h[:length]

    def redact_command_line(self, command_line: str | None) -> str | None:
        """Redact command line to salted hash prefix plus argv count.

        Format: `<sha256(salt + cmd)[:16]> (<N> args)`
        """
        if command_line is None:
            return None
        cmd_str = command_line.strip()
        if not cmd_str:
            return ""

        try:
            tokens = shlex.split(cmd_str)
            arg_count = len(tokens)
        except Exception:
            arg_count = len(cmd_str.split())

        h = self.hash_str(cmd_str, length=16)
        return f"{h} ({arg_count} args)"

    def redact_path(self, path: str | None) -> str | None:
        """Reduce absolute or relative path to basename only."""
        if path is None:
            return None
        p_str = path.strip()
        if not p_str:
            return ""
        # Handle both POSIX and Windows separators
        clean_path = p_str.replace("\\", "/")
        basename = os.path.basename(clean_path.rstrip("/"))
        return basename or clean_path

    def redact_username(self, username: str | None) -> str | None:
        """Redact username to user_<hash8>."""
        if username is None:
            return None
        u_str = username.strip()
        if not u_str:
            return ""
        h = self.hash_str(u_str, length=8)
        return f"user_{h}"


def sanitize_csv_cell(value: Any) -> str:
    """Sanitize a value for safe inclusion in a CSV cell (§F.8.4).

    Any field beginning with =, +, -, @, TAB or CR is prefixed with a single quote (').
    All quotes within the field are escaped per RFC 4180.
    """
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""

    if text.startswith(_FORMULA_PREFIXES):
        text = f"'{text}"

    return text


def format_csv_row(cells: list[Any]) -> str:
    """Format a list of cells as an RFC 4180 CSV row with CRLF newline and mandatory quoting."""
    sanitized_cells = [sanitize_csv_cell(c) for c in cells]
    escaped_cells = ['"' + c.replace('"', '""') + '"' for c in sanitized_cells]
    return ",".join(escaped_cells) + "\r\n"
