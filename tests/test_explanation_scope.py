"""Tests for explanation scope validation and clamping (§F.3.1).
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.presentation.explanation.scope import (
    EpisodeScope,
    RangeScope,
    validate_and_clamp_scope,
)


def test_range_scope_rejects_inverted_and_oversized_ranges() -> None:
    """Range validation: t1 > t0 and span <= max_range_seconds."""
    t0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
    t1 = datetime(2026, 8, 23, 11, 0, 0, tzinfo=UTC)

    # Inverted range
    with pytest.raises(ValueError, match="to_utc must be strictly after from_utc"):
        validate_and_clamp_scope(
            RangeScope(from_utc=t1, to_utc=t0),
            earliest_retained_utc=t0,
            latest_retained_utc=t1,
            max_range_seconds=3600,
        )

    # Equal range (t0 == t1)
    with pytest.raises(ValueError, match="to_utc must be strictly after from_utc"):
        validate_and_clamp_scope(
            RangeScope(from_utc=t0, to_utc=t0),
            earliest_retained_utc=t0,
            latest_retained_utc=t1,
            max_range_seconds=3600,
        )

    # Oversized range (> max_range_seconds = 3600s)
    t_over = datetime(2026, 8, 23, 11, 0, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="exceeds maximum allowed span"):
        validate_and_clamp_scope(
            RangeScope(from_utc=t0, to_utc=t_over),
            earliest_retained_utc=t0,
            latest_retained_utc=t_over,
            max_range_seconds=3600,
        )


def test_scope_clamped_to_retention_sets_flag() -> None:
    """Clamping when requested range extends outside retained window."""
    t_early = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
    t_late = datetime(2026, 8, 23, 11, 0, 0, tzinfo=UTC)

    # Request starts before earliest retained
    req_from = datetime(2026, 8, 23, 9, 45, 0, tzinfo=UTC)
    req_to = datetime(2026, 8, 23, 10, 30, 0, tzinfo=UTC)

    eff_from, eff_to, banner = validate_and_clamp_scope(
        RangeScope(from_utc=req_from, to_utc=req_to),
        earliest_retained_utc=t_early,
        latest_retained_utc=t_late,
        max_range_seconds=7200,
    )

    assert eff_from == t_early
    assert eff_to == req_to
    assert banner.clamped is True
    assert banner.partial is True
    assert banner.requested_from_utc == req_from
    assert banner.requested_to_utc == req_to


def test_episode_scope_resolution_with_padding() -> None:
    """EpisodeScope resolves to episode range plus context padding, clamped."""
    ep_start = datetime(2026, 8, 23, 10, 10, 0, tzinfo=UTC)
    ep_end = datetime(2026, 8, 23, 10, 15, 0, tzinfo=UTC)

    earliest = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
    latest = datetime(2026, 8, 23, 11, 0, 0, tzinfo=UTC)

    def resolver(ep_id: str) -> tuple[datetime, datetime]:
        assert ep_id == "ep-123"
        return ep_start, ep_end

    eff_from, eff_to, banner = validate_and_clamp_scope(
        EpisodeScope(episode_id="ep-123"),
        earliest_retained_utc=earliest,
        latest_retained_utc=latest,
        max_range_seconds=3600,
        padding_seconds=60,
        episode_range_resolver=resolver,
    )

    assert eff_from == datetime(2026, 8, 23, 10, 9, 0, tzinfo=UTC)
    assert eff_to == datetime(2026, 8, 23, 10, 16, 0, tzinfo=UTC)
    assert banner.clamped is False
