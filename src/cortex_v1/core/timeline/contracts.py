"""Domain contracts, page structures, coverage records, and error types for Timeline query API (§F.12).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Literal

__all__ = [
    "RetentionCoverage",
    "TimelineItem",
    "TimelinePage",
    "EpisodeSimilarityBand",
    "EpisodeSimilarity",
    "RecurrenceAnswer",
    "InvalidCursorError",
]


class InvalidCursorError(Exception):
    """Raised when a cursor cannot be decoded or its query fingerprint mismatches."""


def _is_utc(dt: datetime) -> bool:
    if dt.tzinfo is None:
        return False
    offset = dt.utcoffset()
    return offset is not None and offset.total_seconds() == 0


@dataclass(frozen=True, slots=True)
class RetentionCoverage:
    """Retention boundary and coverage status for a queried timeline range.

    MANDATORY on every page, including empty ones.
    """

    earliest_retained_utc: datetime | None
    latest_retained_utc: datetime | None
    requested_from_utc: datetime
    requested_to_utc: datetime
    fully_covered: bool
    uncovered_reason: str | None  # e.g. "requested range starts 3d before the earliest retained record"

    def __post_init__(self) -> None:
        if not _is_utc(self.requested_from_utc):
            raise ValueError("requested_from_utc must be timezone-aware UTC")
        if not _is_utc(self.requested_to_utc):
            raise ValueError("requested_to_utc must be timezone-aware UTC")
        if self.requested_to_utc < self.requested_from_utc:
            raise ValueError("requested_to_utc cannot precede requested_from_utc")
        if self.earliest_retained_utc is not None and not _is_utc(self.earliest_retained_utc):
            raise ValueError("earliest_retained_utc must be timezone-aware UTC")
        if self.latest_retained_utc is not None and not _is_utc(self.latest_retained_utc):
            raise ValueError("latest_retained_utc must be timezone-aware UTC")


@dataclass(frozen=True, slots=True)
class TimelineItem:
    """A single entry on the chronological timeline (event or detection)."""

    item_id: str
    item_kind: str  # "event" or "detection"
    occurred_at_utc: datetime
    event_type: str | None
    actor_identity: str | None
    actor_display_name: str | None
    summary: str
    episode_id: str | None
    details: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not self.item_id:
            raise ValueError("item_id must be non-empty")
        if not _is_utc(self.occurred_at_utc):
            raise ValueError("occurred_at_utc must be timezone-aware UTC")


@dataclass(frozen=True, slots=True)
class TimelinePage:
    """A paginated page of timeline items with mandatory retention coverage metadata."""

    items: tuple[TimelineItem, ...]
    coverage: RetentionCoverage  # MANDATORY on every page, including empty ones
    next_cursor: str | None
    total_estimated: int | None  # None when not cheaply computable. Never a guess.


class EpisodeSimilarityBand(str, Enum):
    """Ordinal confidence band for episode similarity."""

    WEAK = "weak"
    MODERATE = "moderate"
    STRONG = "strong"


@dataclass(frozen=True, slots=True)
class EpisodeSimilarity:
    """Deterministic integer-only similarity comparison against another episode."""

    episode_id: str
    score: int  # 0..100 integer score (no floats)
    band: EpisodeSimilarityBand
    primary_actor_match: bool
    event_type_jaccard_score: int
    shared_rules_score: int
    duration_bucket_score: int

    def __post_init__(self) -> None:
        if not (0 <= self.score <= 100):
            raise ValueError(f"score must be between 0 and 100, got {self.score}")


@dataclass(frozen=True, slots=True)
class RecurrenceAnswer:
    """Three-valued recurrence answer (§F.12)."""

    answer: Literal["yes", "no_within_retention", "unknown_insufficient_coverage"]
    occurrence_count: int
    first_seen_utc: datetime | None
    last_seen_utc: datetime | None
    coverage: RetentionCoverage

    def __post_init__(self) -> None:
        if self.occurrence_count < 0:
            raise ValueError("occurrence_count must be non-negative")
        if self.first_seen_utc is not None and not _is_utc(self.first_seen_utc):
            raise ValueError("first_seen_utc must be timezone-aware UTC")
        if self.last_seen_utc is not None and not _is_utc(self.last_seen_utc):
            raise ValueError("last_seen_utc must be timezone-aware UTC")
