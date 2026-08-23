"""Tests for sanitize_display and hostile-string catalogue (§F.16).
"""
from __future__ import annotations

import pytest

from cortex_v1.presentation.sanitize import sanitize_display


def test_sanitize_display_basic() -> None:
    """Standard strings pass through unchanged or cleaned."""
    assert sanitize_display("worker.exe") == "worker.exe"
    assert sanitize_display("  spaced   out  ") == "spaced out"


def test_sanitize_display_non_string_rejected() -> None:
    """Non-string inputs must raise TypeError."""
    with pytest.raises(TypeError, match="input must be str"):
        sanitize_display(12345)  # type: ignore[arg-type]


def test_sanitize_display_hostile_catalogue() -> None:
    """Hostile string catalogue from §F.16.2 must be neutralized."""
    # 1. Rich/Textual markup: [red]evil[/] -> \[red]evil\[/]
    assert sanitize_display("[red]evil[/]") == "\\[red]evil\\[/]"

    # 2. [/] alone -> \[/]
    assert sanitize_display("[/]") == "\\[/]"

    # 3. ANSI CSI: \x1b[2J\x1b[H -> stripped
    assert sanitize_display("\x1b[2J\x1b[Hclean") == "clean"

    # 4. ANSI OSC: \x1b]0;title\x07 -> stripped
    assert sanitize_display("\x1b]0;title\x07payload") == "payload"

    # 5. NUL and \x7f -> stripped
    assert sanitize_display("nul\x00del\x7f") == "nuldel"

    # 6. Newlines and carriage returns: a\nb\rc -> a b c
    assert sanitize_display("a\nb\rc") == "a b c"

    # 7. RTL override: \u202e -> stripped
    assert sanitize_display("\u202eexe.dab") == "exe.dab"

    # 8. Zero-width joiners / non-joiners -> stripped
    assert sanitize_display("zero\u200bwidth") == "zerowidth"

    # 9. Wide CJK display width truncation: 8 chars wide truncated to 6 cells
    # 'テスト' has width 6 (3 wide chars).
    assert sanitize_display("テスト", max_cells=6) == "テスト"
    assert sanitize_display("テストプロセス", max_cells=6) == "テス…"

    # 10. 10,000-character name truncated to max_cells
    huge = "a" * 10_000
    res = sanitize_display(huge, max_cells=20)
    assert len(res) == 20
    assert res.endswith("…")

    # 11. Empty or whitespace/unprintable only -> returns (unprintable)
    assert sanitize_display("") == "(unprintable)"
    assert sanitize_display("\x00\x1b[2J") == "(unprintable)"
