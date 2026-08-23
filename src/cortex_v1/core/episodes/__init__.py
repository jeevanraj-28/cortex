"""Cortex Phase 3 — Episodes package."""
from __future__ import annotations

from cortex_v1.core.configuration import EpisodeConfig
from cortex_v1.core.episodes.contracts import (
    CorrelationKey,
    CorrelationKind,
    Episode,
    EpisodeCloseReason,
    EpisodeState,
)
from cortex_v1.core.episodes.correlation import (
    derive_correlation_key,
)
from cortex_v1.core.episodes.engine import (
    EpisodeChange,
    EpisodeChangeKind,
    EpisodeEngine,
)
from cortex_v1.core.episodes.recovery import close_orphaned_open_episodes
from cortex_v1.core.episodes.summary import generate_summary

__all__ = [
    "EpisodeState",
    "EpisodeCloseReason",
    "EpisodeConfig",
    "CorrelationKind",
    "CorrelationKey",
    "Episode",
    "derive_correlation_key",
    "EpisodeChangeKind",
    "EpisodeChange",
    "EpisodeEngine",
    "close_orphaned_open_episodes",
    "generate_summary",
]

