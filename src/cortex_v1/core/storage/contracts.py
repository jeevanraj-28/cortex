"""Storage domain contracts, states, retention classes, and reference resolution models.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__ = [
    "StorageState",
    "RetentionClass",
    "ResolutionReason",
    "ResolvedReference",
    "MigrationRecord",
]


class StorageState(str, Enum):
    """Lifecycle states of the storage subsystem."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    RECOVERING = "recovering"
    STOPPED = "stopped"


class RetentionClass(str, Enum):
    """Retention classification for observation records."""

    REFERENCED = "referenced"  # cited by a retained event or detection
    SAMPLED = "sampled"  # kept for rollup
    ROLLED_UP = "rolled_up"  # payload dropped, aggregate survives


class ResolutionReason(str, Enum):
    """Status explanation for cross-record evidence or observation references."""

    RETAINED = "retained"
    PRUNED_BY_RETENTION = "pruned_by_retention"
    NEVER_STORED = "never_stored"


@dataclass(frozen=True, slots=True)
class ResolvedReference:
    """Wrapped provenance reference reporting resolution state without silent gaps."""

    kind: str  # "event" or "observation"
    identifier: str
    resolved: bool
    reason: ResolutionReason

    def __post_init__(self) -> None:
        if not self.kind:
            raise ValueError("kind must be non-empty")
        if not self.identifier:
            raise ValueError("identifier must be non-empty")


@dataclass(frozen=True, slots=True)
class MigrationRecord:
    """Historical migration record stored in schema_migrations."""

    version: int
    name: str
    applied_at: str
    checksum: str

    def __post_init__(self) -> None:
        if self.version <= 0:
            raise ValueError(f"version must be > 0, got {self.version}")
        if not self.name:
            raise ValueError("name must be non-empty")
        if not self.applied_at:
            raise ValueError("applied_at must be non-empty")
        if not self.checksum:
            raise ValueError("checksum must be non-empty")
