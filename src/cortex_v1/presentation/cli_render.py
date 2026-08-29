"""CLI rendering helpers — §F.7.3 human-mode banner and plain-text view helpers.

Zero ANSI by default; ``--color`` is opt-in and never carries meaning alone.
All display strings are routed through ``sanitize_display()`` before output.
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.presentation.sanitize import sanitize_display

__all__ = [
    "render_retained_window_banner",
    "render_store_header",
    "sanitize_for_display",
]

_CORTEX_VERSION = "0.4.0"


def sanitize_for_display(text: str) -> str:
    """Pass a string through the sanitize_display pipeline."""
    return sanitize_display(text)


def render_retained_window_banner(
    *,
    earliest_utc: datetime | None,
    latest_utc: datetime | None,
    store_state: str = "OK",
    requested_from_utc: datetime | None = None,
    requested_to_utc: datetime | None = None,
    clamped: bool = False,
) -> str:
    """Render the §F.7.3 single-line header banner.

    Format::

        cortex 0.4.0 | store: OK | retained: <earliest> .. <latest> | reasoning: OFFLINE (deterministic)

    When the requested range is clamped a second line states the requested and effective range.
    """
    earliest_str = (
        earliest_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if earliest_utc
        else "none"
    )
    latest_str = (
        latest_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if latest_utc
        else "none"
    )

    line1 = (
        f"cortex {_CORTEX_VERSION} | store: {store_state} "
        f"| retained: {earliest_str} .. {latest_str} "
        "| reasoning: OFFLINE (deterministic)"
    )

    lines = [line1]
    if clamped and requested_from_utc and requested_to_utc:
        req_from = requested_from_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        req_to = requested_to_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(
            f"  note: requested {req_from} .. {req_to} was clamped to retained window"
        )

    return "\n".join(lines)


def render_store_header(store_state: str = "OK") -> str:
    """Render store state portion of the header only (no retention window)."""
    return (
        f"cortex {_CORTEX_VERSION} | store: {store_state} "
        "| reasoning: OFFLINE (deterministic)"
    )
