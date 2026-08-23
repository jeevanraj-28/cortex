"""Episode domain contracts, states, close reasons, and correlation primitives."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from cortex_v1.core.detection.contracts import Confidence
from cortex_v1.core.events.envelope import ActorRef, Completeness

__all__ = [
    "CorrelationKey",
    "CorrelationKind",
    "Episode",
    "EpisodeCloseReason",
    "EpisodeState",
]


class EpisodeState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    TIMED_OUT = "timed_out"
    MERGED = "merged"


class EpisodeCloseReason(str, Enum):
    QUIESCENCE = "quiescence"
    MAX_DURATION = "max_duration"
    ACTOR_TERMINAL = "actor_terminal"
    MERGED = "merged"
    CAPACITY = "capacity"
    PROCESS_RESTART = "process_restart"
    SHUTDOWN = "shutdown"


class CorrelationKind(str, Enum):
    ACTOR = "actor"  # a specific process identity
    RESOURCE = "resource"  # a NIC, a volume, a remote endpoint
    SYSTEM = "system"  # host-wide cpu / memory pressure


def _is_utc(dt: datetime) -> bool:
    if dt.tzinfo is None:
        return False
    offset = dt.utcoffset()
    return offset is not None and offset.total_seconds() == 0


@dataclass(frozen=True, slots=True)
class CorrelationKey:
    """Identity-derived grouping key for events and detections."""

    kind: CorrelationKind
    identity: str

    def as_text(self) -> str:
        return f"{self.kind.value}:{self.identity}"


@dataclass(frozen=True, slots=True)
class Episode:
    """An incident or activity sequence bounded in time with explicit provenance."""

    episode_id: str
    episode_version: int
    correlation_key: CorrelationKey
    state: EpisodeState
    opened_at_utc: datetime
    last_activity_at_utc: datetime
    closed_at_utc: datetime | None
    close_reason: EpisodeCloseReason | None
    merged_into_episode_id: str | None
    continues_from_episode_id: str | None
    primary_actor: ActorRef | None
    actors: tuple[ActorRef, ...]  # sorted by (kind, identity)
    event_ids: tuple[str, ...]  # bounded; may be truncated
    event_ids_truncated: bool
    event_count: int  # EXACT, even when event_ids is truncated
    detection_ids: tuple[str, ...]
    detection_count: int
    completeness: Completeness
    confidence: Confidence
    summary: str  # <= 200 chars, template-generated, deterministic
    observed_effects: tuple[str, ...]
    missing_evidence: tuple[str, ...]  # INVARIANT: len >= 1, always
    contrary_evidence: tuple[str, ...]

    def __post_init__(self) -> None:
        # 1. Missing evidence invariant
        if len(self.missing_evidence) < 1:
            raise ValueError(
                "missing_evidence must have len >= 1 — an episode cannot claim complete knowledge"
            )

        # 2. State & lifecycle invariants
        if self.state == EpisodeState.OPEN:
            if self.closed_at_utc is not None:
                raise ValueError("An open episode cannot have closed_at_utc set")
            if self.close_reason is not None:
                raise ValueError("An open episode cannot have a close_reason set")
            if self.merged_into_episode_id is not None:
                raise ValueError("An open episode cannot have merged_into_episode_id set")
        elif self.state in (EpisodeState.CLOSED, EpisodeState.TIMED_OUT):
            if self.closed_at_utc is None:
                raise ValueError(f"A {self.state.value} episode must have closed_at_utc set")
            if self.close_reason is None:
                raise ValueError(f"A {self.state.value} episode must have a close_reason set")
            if self.merged_into_episode_id is not None:
                raise ValueError(f"A {self.state.value} episode cannot have merged_into_episode_id set")
        elif self.state == EpisodeState.MERGED:
            if self.closed_at_utc is None:
                raise ValueError("A merged episode must have closed_at_utc set")
            if self.close_reason != EpisodeCloseReason.MERGED:
                raise ValueError("A merged episode must have close_reason == MERGED")
            if self.merged_into_episode_id is None:
                raise ValueError("A merged episode must have merged_into_episode_id set")

        # 3. Counts vs lists
        if self.event_count < len(self.event_ids):
            raise ValueError(
                f"event_count ({self.event_count}) cannot be less than len(event_ids) ({len(self.event_ids)})"
            )
        if self.detection_count < len(self.detection_ids):
            raise ValueError(
                f"detection_count ({self.detection_count}) cannot be less than len(detection_ids) ({len(self.detection_ids)})"
            )

        # 4. Deterministic actor sorting
        sorted_actors = tuple(sorted(self.actors, key=lambda a: (a.kind.value, a.identity)))
        if self.actors != sorted_actors:
            raise ValueError("Episode actors must be sorted deterministically by (kind, identity)")

        # 5. Datetimes
        if not _is_utc(self.opened_at_utc):
            raise ValueError("opened_at_utc must be timezone-aware UTC")
        if not _is_utc(self.last_activity_at_utc):
            raise ValueError("last_activity_at_utc must be timezone-aware UTC")
        if self.last_activity_at_utc < self.opened_at_utc:
            raise ValueError("last_activity_at_utc cannot precede opened_at_utc")

        if self.closed_at_utc is not None:
            if not _is_utc(self.closed_at_utc):
                raise ValueError("closed_at_utc must be timezone-aware UTC")
            if self.closed_at_utc < self.opened_at_utc:
                raise ValueError("closed_at_utc cannot precede opened_at_utc")
            if self.closed_at_utc < self.last_activity_at_utc:
                raise ValueError("closed_at_utc cannot precede last_activity_at_utc")

        # 6. Summary length
        if len(self.summary) > 200:
            raise ValueError(f"summary must be <= 200 characters, got {len(self.summary)}")
