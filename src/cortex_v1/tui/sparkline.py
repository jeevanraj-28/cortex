"""Deterministic integer-bucketed sparkline renderer (§F.10, §F.12).

Strict rules:
- Pure functional rendering with integer bucketing.
- Gaps (None) are rendered explicitly as gaps without linear interpolation.
- Fixed unicode block characters: ' ▂▃▄▅▆▇█'.
"""
from __future__ import annotations

__all__ = ["render_sparkline"]

_TICKS = "\u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588"


def render_sparkline(
    values: list[float | None],
    *,
    width: int = 16,
    min_val: float = 0.0,
    max_val: float = 100.0,
) -> str:
    """Render a sequence of numeric readings into a fixed-width unicode sparkline."""
    if width <= 0:
        return ""

    span = max_val - min_val
    if span <= 0.0:
        span = 1.0

    # Take the most recent `width` values
    recent = values[-width:] if len(values) > width else values
    padding_needed = width - len(recent)

    chars: list[str] = [" "] * padding_needed

    for val in recent:
        if val is None:
            chars.append(" ")
        else:
            clamped = max(min_val, min(max_val, float(val)))
            fraction = (clamped - min_val) / span
            bucket = min(len(_TICKS) - 1, max(0, int(fraction * len(_TICKS))))
            chars.append(_TICKS[bucket])

    return "".join(chars)
