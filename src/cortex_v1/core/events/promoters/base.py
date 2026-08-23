"""Base protocol and common utilities for Observation -> Event promoters.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from cortex_v1.core.contracts import ObservationResult
from cortex_v1.core.events.envelope import Event

__all__ = [
    "SamplePromoter",
    "parse_observed_utc",
]


class SamplePromoter(Protocol):
    """Protocol for domain-specific observation to event promoters."""

    @property
    def observer_name(self) -> str:
        """Name of the observer this promoter handles."""
        ...

    def promote(self, result: ObservationResult[Any]) -> tuple[Event[Any], ...]:
        """Promote an observation result into zero or more events."""
        ...

    def reset(self) -> None:
        """Reset internal baseline/state after an observation gap."""
        ...


def parse_observed_utc(iso_str: str) -> datetime:
    """Parse ISO UTC string into a timezone-aware UTC datetime."""
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return datetime.now(UTC)
