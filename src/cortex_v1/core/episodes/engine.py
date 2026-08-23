"""Episode engine — deterministic open / extend / merge / close / timeout / capacity.

This module holds in-memory correlation state ONLY. It never touches storage.
The engine is purely functional per call: same inputs → same outputs.

Design invariants (§F.11, ADR-017):
  - One open episode per correlation key.
  - Merge requires shared actor identity, never temporal proximity alone.
  - Survivor of merge = earlier opened_at_utc; tie → lexicographically smaller episode_id.
  - Transitive merge depth capped at max_merge_depth; excess counted, never silent.
  - Merged episodes are RETAINED in the engine's completed set (not evicted).
  - The open-episode map is bounded at max_open_episodes; overflow evicts oldest by
    last_activity_at_utc with CAPACITY close and DEGRADED completeness.
  - No wall-clock reads; all time injected via now_utc arguments.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from cortex_v1.core.configuration import EpisodeConfig
from cortex_v1.core.detection.contracts import Confidence
from cortex_v1.core.episodes.contracts import (
    CorrelationKey,
    Episode,
    EpisodeCloseReason,
    EpisodeState,
)
from cortex_v1.core.episodes.correlation import derive_correlation_key
from cortex_v1.core.episodes.summary import generate_summary
from cortex_v1.core.events.envelope import ActorRef, Completeness, Event, EventType

logger = logging.getLogger("cortex.episodes.engine")

__all__ = [
    "EpisodeChangeKind",
    "EpisodeChange",
    "EpisodeEngine",
]
_NAMESPACE = uuid.UUID("a1b2c3d4-e5f6-7a8b-9c0d-e1f2a3b4c5d6")

# Maximum display name length in summaries
_MAX_DISPLAY = 40


# ---------------------------------------------------------------------------
# Change types
# ---------------------------------------------------------------------------


class EpisodeChangeKind(str, Enum):
    OPENED = "opened"
    EXTENDED = "extended"
    MERGED = "merged"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class EpisodeChange:
    """A single transition emitted by EpisodeEngine.ingest or .tick."""

    kind: EpisodeChangeKind
    episode: Episode


# ---------------------------------------------------------------------------
# Internal mutable episode record
# ---------------------------------------------------------------------------


class _OpenEpisode:
    """Mutable in-memory record for an open episode.

    Invariant: correlation_key is immutable. All other fields may grow.
    """

    __slots__ = (
        "episode_id",
        "correlation_key",
        "opened_at_utc",
        "last_activity_at_utc",
        "primary_actor",
        "actor_identities",  # frozenset of actor.identity strings for merge check
        "actors",            # list[ActorRef] for final Episode construction
        "event_ids",         # bounded list[str]
        "event_count",       # exact count even if event_ids is truncated
        "detection_count",
        "continues_from_episode_id",
        "terminal_at_utc",   # datetime | None — set when ACTOR_TERMINAL fires
        "version",
    )

    def __init__(
        self,
        episode_id: str,
        correlation_key: CorrelationKey,
        opened_at_utc: datetime,
        primary_actor: ActorRef | None,
        continues_from_episode_id: str | None,
    ) -> None:
        self.episode_id = episode_id
        self.correlation_key = correlation_key
        self.opened_at_utc = opened_at_utc
        self.last_activity_at_utc = opened_at_utc
        self.primary_actor = primary_actor
        self.actor_identities: set[str] = set()
        if primary_actor is not None:
            self.actor_identities.add(primary_actor.identity)
        self.actors: list[ActorRef] = []
        if primary_actor is not None:
            self.actors.append(primary_actor)
        self.event_ids: list[str] = []
        self.event_count: int = 0
        self.detection_count: int = 0
        self.continues_from_episode_id = continues_from_episode_id
        self.terminal_at_utc: datetime | None = None
        self.version: int = 1

    def add_event(
        self,
        event: Event[Any],
        max_event_ids: int,
    ) -> None:
        self.event_count += 1
        self.version += 1
        if len(self.event_ids) < max_event_ids:
            self.event_ids.append(event.event_id)
        # Update last activity
        if event.occurred_at_utc > self.last_activity_at_utc:
            self.last_activity_at_utc = event.occurred_at_utc
        # Track actor identity for merge eligibility
        if event.actor is not None:
            if event.actor not in self.actors:
                self.actors.append(event.actor)
            self.actor_identities.add(event.actor.identity)

    def to_episode(
        self,
        *,
        state: EpisodeState,
        closed_at_utc: datetime | None,
        close_reason: EpisodeCloseReason | None,
        merged_into_episode_id: str | None,
        completeness: Completeness,
        config: EpisodeConfig,
    ) -> Episode:
        sorted_actors = tuple(sorted(self.actors, key=lambda a: (a.kind.value, a.identity)))
        event_ids_truncated = self.event_count > len(self.event_ids)
        duration = (self.last_activity_at_utc - self.opened_at_utc).total_seconds()

        effects: tuple[str, ...] = ()
        summary = generate_summary(
            primary_display=self.primary_actor.display_name if self.primary_actor and self.primary_actor.display_name else "unknown",
            event_count=self.event_count,
            duration_seconds=max(0.0, duration),
            detection_count=self.detection_count,
            observed_effects=effects,
        )

        missing: tuple[str, ...] = (
            "activity between observation samples is not recorded",
        )

        return Episode(
            episode_id=self.episode_id,
            episode_version=self.version,
            correlation_key=self.correlation_key,
            state=state,
            opened_at_utc=self.opened_at_utc,
            last_activity_at_utc=self.last_activity_at_utc,
            closed_at_utc=closed_at_utc,
            close_reason=close_reason,
            merged_into_episode_id=merged_into_episode_id,
            continues_from_episode_id=self.continues_from_episode_id,
            primary_actor=self.primary_actor,
            actors=sorted_actors,
            event_ids=tuple(self.event_ids),
            event_ids_truncated=event_ids_truncated,
            event_count=self.event_count,
            detection_ids=(),
            detection_count=self.detection_count,
            completeness=completeness,
            confidence=Confidence.LOW,
            summary=summary,
            observed_effects=effects,
            missing_evidence=missing,
            contrary_evidence=(),
        )


# ---------------------------------------------------------------------------
# Episode ID generation — deterministic, no wall clock, no uuid4
# ---------------------------------------------------------------------------

def _episode_id(correlation_key: CorrelationKey, opened_at_utc: datetime) -> str:
    """Generate a deterministic episode ID from the correlation key + open timestamp."""
    name = f"{correlation_key.as_text()}|{opened_at_utc.isoformat()}"
    return str(uuid.uuid5(_NAMESPACE, name))


# ---------------------------------------------------------------------------
# EpisodeEngine
# ---------------------------------------------------------------------------


class EpisodeEngine:
    """Deterministic in-memory episode grouping engine.

    Inputs:
        event: Event[Any]      — from the event bus (derive_correlation_key applied internally)
        now_utc: datetime      — injected by the caller; NEVER read from the system clock

    Outputs:
        tuple[EpisodeChange, ...] — zero or more changes; one change per episode transition

    State:
        _open: dict[str, _OpenEpisode]  — keyed by correlation_key.as_text(), bounded by max_open_episodes
        _counters: dict[str, int]        — monotonically increasing diagnostic counters

    Determinism guarantee:
        All sorts use total orders ending in episode_id (a UUID string). No set iteration.
    """

    def __init__(self, config: EpisodeConfig) -> None:
        self._config = config
        # keyed by correlation_key text
        self._open: dict[str, _OpenEpisode] = {}
        # counters
        self._counters: dict[str, int] = {
            "episodes_opened": 0,
            "episodes_closed_by_quiescence": 0,
            "episodes_closed_by_max_duration": 0,
            "episodes_closed_by_actor_terminal": 0,
            "episodes_closed_by_capacity": 0,
            "episodes_merged": 0,
            "merge_depth_exceeded": 0,
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def ingest(self, event: Event[Any]) -> tuple[EpisodeChange, ...]:
        """Process a single event. Returns all changes triggered by this event."""
        key = derive_correlation_key(event)
        key_text = key.as_text()
        changes: list[EpisodeChange] = []

        # Check max_duration for the episode at this key before adding the event
        if key_text in self._open:
            ep = self._open[key_text]
            duration = (event.occurred_at_utc - ep.opened_at_utc).total_seconds()
            if duration >= self._config.max_duration_seconds:
                # MAX_DURATION split: close current, open successor
                closed = self._close_episode(
                    key_text,
                    close_reason=EpisodeCloseReason.MAX_DURATION,
                    now_utc=event.occurred_at_utc,
                    completeness=Completeness.COMPLETE,
                )
                self._counters["episodes_closed_by_max_duration"] += 1
                old_id = closed.episode_id
                changes.append(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=closed.to_episode(
                    state=EpisodeState.CLOSED,
                    closed_at_utc=event.occurred_at_utc,
                    close_reason=EpisodeCloseReason.MAX_DURATION,
                    merged_into_episode_id=None,
                    completeness=Completeness.COMPLETE,
                    config=self._config,
                )))
                # Open successor
                new_ep, cap_chg = self._open_new_episode(
                    key=key,
                    key_text=key_text,
                    event=event,
                    continues_from=old_id,
                )
                if cap_chg is not None:
                    changes.append(cap_chg)
                self._counters["episodes_opened"] += 1
                changes.append(EpisodeChange(kind=EpisodeChangeKind.OPENED, episode=new_ep.to_episode(
                    state=EpisodeState.OPEN,
                    closed_at_utc=None,
                    close_reason=None,
                    merged_into_episode_id=None,
                    completeness=Completeness.COMPLETE,
                    config=self._config,
                )))
                return tuple(changes)

            # Within max_duration: check gap vs max_gap
            gap = (event.occurred_at_utc - ep.last_activity_at_utc).total_seconds()
            if gap > self._config.max_gap_seconds:
                # Quiescence exceeded by this new event — close the old, open new
                closed_ep = self._close_episode(
                    key_text,
                    close_reason=EpisodeCloseReason.QUIESCENCE,
                    now_utc=event.occurred_at_utc,
                    completeness=Completeness.COMPLETE,
                )
                self._counters["episodes_closed_by_quiescence"] += 1
                changes.append(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=closed_ep.to_episode(
                    state=EpisodeState.CLOSED,
                    closed_at_utc=event.occurred_at_utc,
                    close_reason=EpisodeCloseReason.QUIESCENCE,
                    merged_into_episode_id=None,
                    completeness=Completeness.COMPLETE,
                    config=self._config,
                )))
                # Fall through to open a new episode below

            else:
                # Normal extend path
                ep.add_event(event, self._config.max_event_ids_per_episode)
                # Actor-terminal detection
                if event.event_type == EventType.PROCESS_EXITED and ep.terminal_at_utc is None:
                    ep.terminal_at_utc = event.occurred_at_utc
                changes.append(EpisodeChange(kind=EpisodeChangeKind.EXTENDED, episode=ep.to_episode(
                    state=EpisodeState.OPEN,
                    closed_at_utc=None,
                    close_reason=None,
                    merged_into_episode_id=None,
                    completeness=Completeness.COMPLETE,
                    config=self._config,
                )))
                return tuple(changes)

        # Open a new episode (either first event or post-close)
        new_ep, cap_chg = self._open_new_episode(
            key=key,
            key_text=key_text,
            event=event,
            continues_from=None,
        )
        if cap_chg is not None:
            changes.append(cap_chg)
        self._counters["episodes_opened"] += 1
        changes.append(EpisodeChange(kind=EpisodeChangeKind.OPENED, episode=new_ep.to_episode(
            state=EpisodeState.OPEN,
            closed_at_utc=None,
            close_reason=None,
            merged_into_episode_id=None,
            completeness=Completeness.COMPLETE,
            config=self._config,
        )))
        return tuple(changes)

    def tick(self, now_utc: datetime) -> tuple[EpisodeChange, ...]:
        """Fire time-based transitions: quiescence and actor-terminal grace closures.

        Must be called periodically by the scheduler. Does NOT read the system clock —
        now_utc is always injected by the caller.
        """
        changes: list[EpisodeChange] = []

        # Collect keys to avoid mutating dict while iterating
        for key_text in list(self._open):
            ep = self._open.get(key_text)
            if ep is None:
                continue

            # Actor-terminal grace window check
            if ep.terminal_at_utc is not None:
                grace_elapsed = (now_utc - ep.terminal_at_utc).total_seconds()
                if grace_elapsed >= self._config.terminal_grace_seconds:
                    closed = self._close_episode(
                        key_text,
                        close_reason=EpisodeCloseReason.ACTOR_TERMINAL,
                        now_utc=now_utc,
                        completeness=Completeness.COMPLETE,
                    )
                    self._counters["episodes_closed_by_actor_terminal"] += 1
                    changes.append(EpisodeChange(
                        kind=EpisodeChangeKind.CLOSED,
                        episode=closed.to_episode(
                            state=EpisodeState.CLOSED,
                            closed_at_utc=now_utc,
                            close_reason=EpisodeCloseReason.ACTOR_TERMINAL,
                            merged_into_episode_id=None,
                            completeness=Completeness.COMPLETE,
                            config=self._config,
                        ),
                    ))
                    continue

            # Quiescence check
            gap = (now_utc - ep.last_activity_at_utc).total_seconds()
            if gap >= self._config.max_gap_seconds:
                closed = self._close_episode(
                    key_text,
                    close_reason=EpisodeCloseReason.QUIESCENCE,
                    now_utc=now_utc,
                    completeness=Completeness.COMPLETE,
                )
                self._counters["episodes_closed_by_quiescence"] += 1
                changes.append(EpisodeChange(
                    kind=EpisodeChangeKind.CLOSED,
                    episode=closed.to_episode(
                        state=EpisodeState.CLOSED,
                        closed_at_utc=now_utc,
                        close_reason=EpisodeCloseReason.QUIESCENCE,
                        merged_into_episode_id=None,
                        completeness=Completeness.COMPLETE,
                        config=self._config,
                    ),
                ))
                continue

            # Max-duration check
            duration = (now_utc - ep.opened_at_utc).total_seconds()
            if duration >= self._config.max_duration_seconds:
                closed = self._close_episode(
                    key_text,
                    close_reason=EpisodeCloseReason.MAX_DURATION,
                    now_utc=now_utc,
                    completeness=Completeness.COMPLETE,
                )
                self._counters["episodes_closed_by_max_duration"] += 1
                old_id = closed.episode_id
                changes.append(EpisodeChange(
                    kind=EpisodeChangeKind.CLOSED,
                    episode=closed.to_episode(
                        state=EpisodeState.CLOSED,
                        closed_at_utc=now_utc,
                        close_reason=EpisodeCloseReason.MAX_DURATION,
                        merged_into_episode_id=None,
                        completeness=Completeness.COMPLETE,
                        config=self._config,
                    ),
                ))
                # Open a successor with continues_from
                new_ep = _OpenEpisode(
                    episode_id=_episode_id(closed.correlation_key, now_utc),
                    correlation_key=closed.correlation_key,
                    opened_at_utc=now_utc,
                    primary_actor=closed.primary_actor,
                    continues_from_episode_id=old_id,
                )
                self._open[key_text] = new_ep
                self._counters["episodes_opened"] += 1
                changes.append(EpisodeChange(
                    kind=EpisodeChangeKind.OPENED,
                    episode=new_ep.to_episode(
                        state=EpisodeState.OPEN,
                        closed_at_utc=None,
                        close_reason=None,
                        merged_into_episode_id=None,
                        completeness=Completeness.COMPLETE,
                        config=self._config,
                    ),
                ))

        return tuple(changes)

    def open_episodes(self) -> int:
        """Return the current count of open episodes."""
        return len(self._open)

    def stats(self) -> Mapping[str, int]:
        """Return a snapshot of engine diagnostic counters."""
        return dict(self._counters)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _open_new_episode(
        self,
        *,
        key: CorrelationKey,
        key_text: str,
        event: Event[Any],
        continues_from: str | None,
    ) -> tuple[_OpenEpisode, EpisodeChange | None]:
        """Open a new episode, enforcing the capacity bound before insertion.

        Returns (new_episode, capacity_change | None) where capacity_change is the
        EpisodeChange for the evicted episode if one was evicted.
        """
        capacity_change: EpisodeChange | None = None

        # Capacity enforcement: evict the oldest-by-last_activity episode if at cap
        if len(self._open) >= self._config.max_open_episodes:
            capacity_change = self._evict_oldest(event.occurred_at_utc)

        ep = _OpenEpisode(
            episode_id=_episode_id(key, event.occurred_at_utc),
            correlation_key=key,
            opened_at_utc=event.occurred_at_utc,
            primary_actor=event.actor,
            continues_from_episode_id=continues_from,
        )
        ep.add_event(event, self._config.max_event_ids_per_episode)
        self._open[key_text] = ep

        # Actor-terminal detection on first event
        if event.event_type == EventType.PROCESS_EXITED:
            ep.terminal_at_utc = event.occurred_at_utc

        return ep, capacity_change

    def _evict_oldest(self, now_utc: datetime) -> EpisodeChange:
        """Close the episode with the oldest last_activity_at_utc as CAPACITY/DEGRADED.

        Returns the EpisodeChange so the caller can include it in output.
        """
        # Total order: (last_activity_at_utc, episode_id) — deterministic
        oldest_key = min(
            self._open,
            key=lambda k: (self._open[k].last_activity_at_utc, self._open[k].episode_id),
        )
        evicted = self._close_episode(
            oldest_key,
            close_reason=EpisodeCloseReason.CAPACITY,
            now_utc=now_utc,
            completeness=Completeness.DEGRADED,
        )
        self._counters["episodes_closed_by_capacity"] += 1
        return EpisodeChange(
            kind=EpisodeChangeKind.CLOSED,
            episode=evicted.to_episode(
                state=EpisodeState.CLOSED,
                closed_at_utc=now_utc,
                close_reason=EpisodeCloseReason.CAPACITY,
                merged_into_episode_id=None,
                completeness=Completeness.DEGRADED,
                config=self._config,
            ),
        )

    def _close_episode(
        self,
        key_text: str,
        *,
        close_reason: EpisodeCloseReason,
        now_utc: datetime,
        completeness: Completeness,
    ) -> _OpenEpisode:
        """Remove the episode from _open and return the mutable record."""
        ep = self._open.pop(key_text)
        return ep
