"""Tests for three-valued recurrence assessment (§F.3.4).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.presentation.contracts import EpistemicLevel
from cortex_v1.presentation.explanation.recurrence import evaluate_recurrence
from cortex_v1.presentation.templates import TemplateId


def test_recurrence_three_valued_states() -> None:
    """Three-valued recurrence distinction: seen, not seen in window, unknown."""
    earliest = datetime(2026, 8, 16, 9, 14, 2, tzinfo=UTC)
    now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    # Lookback 7 days (604800s)
    lookback_seconds = 604800

    # 1. Found N similar episodes
    tid1, slots1, level1 = evaluate_recurrence(
        similar_count=3,
        earliest_retained_utc=earliest,
        now_utc=now,
        lookback_seconds=lookback_seconds,
    )
    assert tid1 == TemplateId.R_SEEN_BEFORE
    assert slots1 == (("count", "3"),)
    assert level1 == EpistemicLevel.CORRELATED

    # 2. 0 found, but window adequately covers the lookback (now - earliest >= 7 days)
    tid2, slots2, level2 = evaluate_recurrence(
        similar_count=0,
        earliest_retained_utc=earliest,
        now_utc=now,
        lookback_seconds=lookback_seconds,
    )
    assert tid2 == TemplateId.R_NOT_SEEN_IN_WINDOW
    assert level2 == EpistemicLevel.CORRELATED

    # 3. 0 found, but window is inadequate (e.g. earliest is only 1 day ago)
    inadequate_earliest = datetime(2026, 8, 22, 16, 28, 17, tzinfo=UTC)
    tid3, slots3, level3 = evaluate_recurrence(
        similar_count=0,
        earliest_retained_utc=inadequate_earliest,
        now_utc=now,
        lookback_seconds=lookback_seconds,
    )
    assert tid3 == TemplateId.R_UNKNOWN_NOT_RETAINED
    assert level3 == EpistemicLevel.INSUFFICIENT
