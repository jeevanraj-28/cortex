"""Tests for fixed-width UTC microsecond timestamp formatting and parsing."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from cortex_v1.core.storage.timeformat import format_utc, parse_utc


def test_format_utc_is_fixed_width_and_microsecond_precise() -> None:
    dt1 = datetime(2026, 8, 23, 12, 0, 0, 0, tzinfo=UTC)
    s1 = format_utc(dt1)
    assert len(s1) == 27
    assert s1 == "2026-08-23T12:00:00.000000Z"

    dt2 = datetime(2026, 8, 23, 12, 0, 0, 123456, tzinfo=UTC)
    s2 = format_utc(dt2)
    assert len(s2) == 27
    assert s2 == "2026-08-23T12:00:00.123456Z"


def test_format_utc_lexicographic_order_equals_chronological_order() -> None:
    dts = [
        datetime(2025, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
        datetime(2026, 1, 1, 0, 0, 0, 0, tzinfo=UTC),
        datetime(2026, 8, 23, 10, 15, 30, 100, tzinfo=UTC),
        datetime(2026, 8, 23, 10, 15, 30, 200, tzinfo=UTC),
        datetime(2026, 8, 23, 10, 15, 31, 0, tzinfo=UTC),
        datetime(2027, 1, 1, 0, 0, 0, 0, tzinfo=UTC),
    ]
    formatted = [format_utc(d) for d in dts]
    assert formatted == sorted(formatted)


def test_format_utc_rejects_naive_datetime() -> None:
    naive_dt = datetime(2026, 8, 23, 12, 0, 0)
    with pytest.raises(ValueError, match="naive"):
        format_utc(naive_dt)

    non_utc_dt = datetime(2026, 8, 23, 12, 0, 0, tzinfo=timezone(timedelta(hours=5)))
    with pytest.raises(ValueError, match="UTC"):
        format_utc(non_utc_dt)


def test_parse_utc_roundtrips_every_format_utc_output() -> None:
    dts = [
        datetime(2026, 1, 1, 0, 0, 0, 0, tzinfo=UTC),
        datetime(2026, 8, 23, 12, 34, 56, 789012, tzinfo=UTC),
        datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
    ]
    for dt in dts:
        formatted = format_utc(dt)
        parsed = parse_utc(formatted)
        assert parsed == dt
        assert parsed.tzinfo == UTC
