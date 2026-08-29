"""Display sanitization pipeline for untrusted external strings (§F.16, ADR-025).
"""
from __future__ import annotations

import re
import unicodedata

__all__ = [
    "quoted_data",
    "sanitize_display",
]

_ANSI_PATTERN = re.compile(
    r"\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])"
)

# Bidi overrides, zero-width chars, and unassigned/private use code points
_FORBIDDEN_CODEPOINTS = frozenset(
    list(range(0x202A, 0x202F))  # LRE, RLE, PDF, LRO, RLO
    + list(range(0x2066, 0x206A))  # LRI, RLI, FSI, PDI
    + list(range(0x200B, 0x2010))  # Zero-width spaces and joiners
    + [0xFEFF]  # BOM / ZWNBSP
)


def _char_display_width(char: str) -> int:
    """Return terminal display cell width of a single character (1 or 2)."""
    ea = unicodedata.east_asian_width(char)
    if ea in ("W", "F"):
        return 2
    return 1


def sanitize_display(raw: str, *, max_cells: int = 80) -> str:
    """Make an externally-sourced string safe to display in CLI, API, or TUI.

    Order is significant:
      1. reject non-str input
      2. NFC-normalize
      3. strip C0/C1 controls except none (tabs and newlines become spaces)
      4. strip ANSI CSI/OSC sequences
      5. escape Rich/Textual markup: '[' -> '\\['
      6. replace unassigned/private-use and bidi overrides
      7. collapse runs of whitespace to a single space
      8. truncate to max_cells by DISPLAY WIDTH (East-Asian wide = 2), append ellipsis glyph
      9. if the result is empty, return placeholder "(unprintable)"
    """
    if not isinstance(raw, str):
        raise TypeError(f"input must be str, got {type(raw).__name__}")

    # 1. Strip ANSI sequences first
    text = _ANSI_PATTERN.sub("", raw)

    # 2. NFC normalize
    text = unicodedata.normalize("NFC", text)

    # 3. Replace tabs/newlines with space, strip other control chars and forbidden codepoints
    cleaned_chars: list[str] = []
    for ch in text:
        cp = ord(ch)
        if ch in ("\r", "\n", "\t"):
            cleaned_chars.append(" ")
        elif cp < 32 or (127 <= cp < 160):
            # C0/C1 control characters
            continue
        elif cp in _FORBIDDEN_CODEPOINTS or (0xE000 <= cp <= 0xF8FF) or (0xFFF0 <= cp <= 0xFFFF):
            # Private use, bidi override, zero-width
            continue
        else:
            cleaned_chars.append(ch)

    text = "".join(cleaned_chars)

    # 4. Escape Rich/Textual markup: '[' -> '\['
    text = text.replace("[", "\\[")

    # 5. Collapse whitespace
    text = " ".join(text.split())

    # 6. Truncate by display width
    current_width = 0
    truncated_chars: list[str] = []
    for ch in text:
        w = _char_display_width(ch)
        if current_width + w > max_cells:
            # Must truncate and append ellipsis
            # Ensure ellipsis fits
            while truncated_chars and current_width + 1 > max_cells:
                popped = truncated_chars.pop()
                current_width -= _char_display_width(popped)
            truncated_chars.append("…")
            break
        truncated_chars.append(ch)
        current_width += w

    result = "".join(truncated_chars).strip()
    if not result:
        return "(unprintable)"

    return result


def quoted_data(raw: str, *, max_cells: int = 240) -> str:
    """Make an untrusted string safe and encapsulate it inside explicit quoted delimiters."""
    sanitized = sanitize_display(raw, max_cells=max_cells)
    escaped = sanitized.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'

