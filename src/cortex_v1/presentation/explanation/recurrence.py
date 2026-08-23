"""Three-valued recurrence assessment (§F.3.4).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.presentation.contracts import EpistemicLevel
from cortex_v1.presentation.templates import TemplateId

__all__ = ["evaluate_recurrence"]


def evaluate_recurrence(
    *,
    similar_count: int,
    earliest_retained_utc: datetime | None,
    now_utc: datetime,
    lookback_seconds: int,
) -> tuple[TemplateId, tuple[tuple[str, str], ...], EpistemicLevel]:
    """Derive three-valued recurrence template and level from similar episode query results."""
    if similar_count > 0:
        return (
            TemplateId.R_SEEN_BEFORE,
            (("count", str(similar_count)),),
            EpistemicLevel.CORRELATED,
        )

    earliest_str = (
        earliest_retained_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if earliest_retained_utc
        else "unknown"
    )

    if earliest_retained_utc is not None:
        retained_span_seconds = (now_utc - earliest_retained_utc).total_seconds()
        if retained_span_seconds >= lookback_seconds:
            # Genuinely not seen within adequate lookback window
            return (
                TemplateId.R_NOT_SEEN_IN_WINDOW,
                (("earliest_utc", earliest_str),),
                EpistemicLevel.CORRELATED,
            )

    # Inadequate window -> unknown
    return (
        TemplateId.R_UNKNOWN_NOT_RETAINED,
        (("earliest_utc", earliest_str),),
        EpistemicLevel.INSUFFICIENT,
    )
