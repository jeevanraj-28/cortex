"""Replay domain contracts, requests, results, and error types (§F.13).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from cortex_v1.core.detection.contracts import Detection
from cortex_v1.core.episodes.contracts import Episode
from cortex_v1.core.timeline.contracts import RetentionCoverage

__all__ = [
    "SchemaDriftError",
    "ReplayRequest",
    "ReplayResult",
]


class SchemaDriftError(Exception):
    """Raised when replaying stored events whose schema_version differs from current."""


def _is_utc(dt: datetime) -> bool:
    if dt.tzinfo is None:
        return False
    offset = dt.utcoffset()
    return offset is not None and offset.total_seconds() == 0


@dataclass(frozen=True, slots=True)
class ReplayRequest:
    """Request specification for replaying stored historical evidence.

    Bounded time range is strictly mandatory.
    """

    from_utc: datetime
    to_utc: datetime
    detector_config_fingerprint: str
    allow_schema_drift: bool = False

    def __post_init__(self) -> None:
        if not _is_utc(self.from_utc):
            raise ValueError("from_utc must be timezone-aware UTC")
        if not _is_utc(self.to_utc):
            raise ValueError("to_utc must be timezone-aware UTC")
        if self.to_utc < self.from_utc:
            raise ValueError(f"to_utc ({self.to_utc}) cannot precede from_utc ({self.from_utc})")
        if not self.detector_config_fingerprint:
            raise ValueError("detector_config_fingerprint must be non-empty")


@dataclass(frozen=True, slots=True)
class ReplayResult:
    """Deterministic output of a stored evidence replay execution."""

    events_replayed: int
    detections_produced: tuple[Detection, ...]
    episodes_produced: tuple[Episode, ...]
    matched_stored_detection_ids: tuple[str, ...]
    unmatched_stored_detection_ids: tuple[str, ...]
    new_detection_ids: tuple[str, ...]
    schema_versions_seen: tuple[int, ...]
    drift_notes: tuple[str, ...]
    coverage: RetentionCoverage
    output_fingerprint: str  # fingerprint(canonical_json(everything above))
