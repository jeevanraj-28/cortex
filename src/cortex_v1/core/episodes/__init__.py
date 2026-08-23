"""Cortex Phase 3 — Episodes package."""
from __future__ import annotations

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

__all__ = [
    "EpisodeState",
    "EpisodeCloseReason",
    "CorrelationKind",
    "CorrelationKey",
    "Episode",
    "derive_correlation_key",
]
