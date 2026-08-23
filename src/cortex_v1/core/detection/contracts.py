"""Detection domain contracts, enums, evidence refs, and Detection envelope.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

__all__ = [
    "Severity",
    "Confidence",
    "EvidenceKind",
    "EvidenceRef",
    "Detection",
]


class Severity(str, Enum):
    """Detection severity level."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Confidence(str, Enum):
    """Ordinal confidence level — never a percentage."""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class EvidenceKind(str, Enum):
    """Kind of entity referenced as evidence."""

    EVENT = "event"
    OBSERVATION = "observation"


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    """Explicit reference linking a detection to an event or observation."""

    kind: EvidenceKind
    identifier: str

    def __post_init__(self) -> None:
        if not self.identifier:
            raise ValueError("EvidenceRef identifier must be non-empty")


@dataclass(frozen=True, slots=True)
class Detection:
    """Immutable, evidence-linked, limitation-carrying detection record."""

    detection_id: str
    rule_id: str
    rule_version: str
    scope_key: str
    detected_at_utc: datetime
    window_start_utc: datetime
    window_end_utc: datetime
    severity: Severity
    confidence: Confidence
    summary: str
    evidence: tuple[EvidenceRef, ...]
    evidence_truncated: bool
    limitations: tuple[str, ...]
    recurrence_count: int
    first_seen_utc: datetime
    last_seen_utc: datetime

    def __post_init__(self) -> None:
        if not self.detection_id:
            raise ValueError("detection_id must be non-empty")
        if not self.rule_id:
            raise ValueError("rule_id must be non-empty")
        if not self.rule_version:
            raise ValueError("rule_version must be non-empty")
        if not self.scope_key:
            raise ValueError("scope_key must be non-empty")

        # Invariant 1: len(evidence) >= 1
        if len(self.evidence) < 1:
            raise ValueError("evidence must have len >= 1")

        # Invariant 2: len(limitations) >= 1
        if len(self.limitations) < 1:
            raise ValueError("limitations must have len >= 1")

        # Invariant 3: window_start <= window_end
        if self.window_start_utc > self.window_end_utc:
            raise ValueError("window_start_utc must be <= window_end_utc")

        # Invariant 4: first_seen <= last_seen
        if self.first_seen_utc > self.last_seen_utc:
            raise ValueError("first_seen_utc must be <= last_seen_utc")

        # Invariant 5: recurrence_count >= 1
        if self.recurrence_count < 1:
            raise ValueError(f"recurrence_count must be >= 1, got {self.recurrence_count}")

        # Invariant 6: tz-aware UTC datetimes
        for field_name, dt_val in [
            ("detected_at_utc", self.detected_at_utc),
            ("window_start_utc", self.window_start_utc),
            ("window_end_utc", self.window_end_utc),
            ("first_seen_utc", self.first_seen_utc),
            ("last_seen_utc", self.last_seen_utc),
        ]:
            if dt_val.tzinfo is None:
                raise ValueError(f"{field_name} must be timezone-aware (got naive datetime)")

        # Invariant 7: summary non-empty and <= 200 chars
        if not self.summary:
            raise ValueError("summary must be non-empty")
        if len(self.summary) > 200:
            raise ValueError(f"summary must be <= 200 characters, got {len(self.summary)}")
