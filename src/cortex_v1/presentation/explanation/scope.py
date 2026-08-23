"""Explanation scope definitions, validation, and clamping (§F.3.1).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from cortex_v1.presentation.contracts import CoverageBanner

__all__ = [
    "RangeScope",
    "EpisodeScope",
    "ExplanationScope",
    "validate_and_clamp_scope",
]


@dataclass(frozen=True, slots=True)
class RangeScope:
    from_utc: datetime
    to_utc: datetime


@dataclass(frozen=True, slots=True)
class EpisodeScope:
    episode_id: str


ExplanationScope = RangeScope | EpisodeScope


def validate_and_clamp_scope(
    scope: ExplanationScope,
    *,
    earliest_retained_utc: datetime | None,
    latest_retained_utc: datetime | None,
    max_range_seconds: int,
    padding_seconds: int = 60,
    episode_range_resolver: Callable[[str], tuple[datetime, datetime]] | None = None,
) -> tuple[datetime, datetime, CoverageBanner]:
    """Validate requested scope and clamp to retained window bounds with explicit coverage tracking."""
    if isinstance(scope, RangeScope):
        req_from = scope.from_utc
        req_to = scope.to_utc
    elif isinstance(scope, EpisodeScope):
        if episode_range_resolver is None:
            raise ValueError("episode_range_resolver is required to evaluate EpisodeScope")
        ep_start, ep_end = episode_range_resolver(scope.episode_id)
        pad = timedelta(seconds=padding_seconds)
        req_from = ep_start - pad
        req_to = ep_end + pad
    else:
        raise TypeError(f"unsupported scope type: {type(scope).__name__}")

    if req_to <= req_from:
        raise ValueError(f"to_utc must be strictly after from_utc (from={req_from}, to={req_to})")

    span_seconds = (req_to - req_from).total_seconds()
    if span_seconds > max_range_seconds:
        raise ValueError(
            f"requested span of {span_seconds}s exceeds maximum allowed span of {max_range_seconds}s"
        )

    clamped = False
    partial = False
    eff_from = req_from
    eff_to = req_to

    if earliest_retained_utc is not None:
        if eff_from < earliest_retained_utc:
            eff_from = earliest_retained_utc
            clamped = True
            partial = True

    if latest_retained_utc is not None:
        if eff_to > latest_retained_utc:
            eff_to = latest_retained_utc
            clamped = True
            partial = True

    banner = CoverageBanner(
        earliest_retained_utc=earliest_retained_utc,
        latest_retained_utc=latest_retained_utc,
        requested_from_utc=req_from,
        requested_to_utc=req_to,
        clamped=clamped,
        partial=partial,
    )

    return eff_from, eff_to, banner
