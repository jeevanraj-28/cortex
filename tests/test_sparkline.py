"""Unit tests for deterministic sparkline renderer (§F.10, §F.12).
"""
from __future__ import annotations

from cortex_v1.tui.sparkline import render_sparkline


def test_sparkline_is_integer_bucketed_and_deterministic() -> None:
    """Sparkline produces deterministic unicode block characters."""
    values = [0.0, 12.5, 25.0, 37.5, 50.0, 62.5, 75.0, 87.5, 100.0]
    out = render_sparkline(values, width=9, min_val=0.0, max_val=100.0)
    assert len(out) == 9
    assert out[0] == "\u2581"
    assert out[-1] == "\u2588"
    assert out == "\u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588\u2588"


def test_sparkline_handles_gaps_without_interpolating() -> None:
    """Gaps (None) render strictly as spaces without linear interpolation."""
    values = [100.0, None, None, 100.0]
    out = render_sparkline(values, width=4)
    assert len(out) == 4
    assert out[0] == "\u2588"
    assert out[1] == " "
    assert out[2] == " "
    assert out[3] == "\u2588"


def test_sparkline_width_and_clamping() -> None:
    """Sparkline respects width parameter and clamps out-of-range values."""
    values = [-50.0, 150.0]
    out = render_sparkline(values, width=6, min_val=0.0, max_val=100.0)
    assert len(out) == 6
    # Left-padded with spaces
    assert out == "    \u2581\u2588"
