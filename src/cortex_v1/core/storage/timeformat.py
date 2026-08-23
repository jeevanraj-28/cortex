"""Fixed-width UTC timestamp formatting and parsing.

All stored timestamps in SQLite are formatted with microsecond precision and 'Z' suffix (27 chars).
Lexicographic ordering is strictly equivalent to chronological ordering.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime

__all__ = [
    "UTC_TEXT_FORMAT",
    "format_utc",
    "parse_utc",
]

UTC_TEXT_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"

_UTC_PATTERN = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})\.(\d{6})Z$"
)


def format_utc(value: datetime) -> str:
    """Format a timezone-aware UTC datetime into fixed-width 27-character ISO-8601 text.

    Format: YYYY-MM-DDTHH:MM:SS.ffffffZ
    Raises:
        ValueError: If value is naive or not UTC.
    """
    if value.tzinfo is None:
        raise ValueError("Datetime must be timezone-aware UTC, got naive datetime")
    offset = value.utcoffset()
    if offset is None or offset.total_seconds() != 0:
        raise ValueError(f"Datetime must have UTC offset 0, got {offset}")

    return value.astimezone(UTC).strftime(UTC_TEXT_FORMAT)


def parse_utc(value: str) -> datetime:
    """Parse a fixed-width 27-character UTC timestamp into a timezone-aware UTC datetime.

    Raises:
        ValueError: If string format does not match fixed-width microsecond pattern.
    """
    if not isinstance(value, str) or len(value) != 27:
        raise ValueError(f"Expected 27-character UTC timestamp string, got {value!r}")

    m = _UTC_PATTERN.match(value)
    if not m:
        raise ValueError(f"Invalid fixed-width UTC timestamp format: {value!r}")

    year, month, day, hour, minute, second, microsecond = (int(g) for g in m.groups())
    return datetime(
        year=year,
        month=month,
        day=day,
        hour=hour,
        minute=minute,
        second=second,
        microsecond=microsecond,
        tzinfo=UTC,
    )
