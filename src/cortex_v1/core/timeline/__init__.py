"""Cortex Phase 3 — Timeline query API package (§F.12)."""
from __future__ import annotations

from cortex_v1.core.timeline.contracts import (
    EpisodeSimilarity,
    EpisodeSimilarityBand,
    InvalidCursorError,
    RecurrenceAnswer,
    RetentionCoverage,
    TimelineItem,
    TimelinePage,
)
from cortex_v1.core.timeline.cursors import (
    decode_cursor,
    encode_cursor,
)
from cortex_v1.core.timeline.queries import TimelineEngine
from cortex_v1.core.timeline.replay import StoredEvidenceReplayEngine
from cortex_v1.core.timeline.replay_contracts import (
    ReplayRequest,
    ReplayResult,
    SchemaDriftError,
)
from cortex_v1.core.timeline.similarity import (
    calculate_episode_similarity,
    duration_bucket,
)

__all__ = [
    "RetentionCoverage",
    "TimelineItem",
    "TimelinePage",
    "EpisodeSimilarityBand",
    "EpisodeSimilarity",
    "RecurrenceAnswer",
    "InvalidCursorError",
    "encode_cursor",
    "decode_cursor",
    "calculate_episode_similarity",
    "duration_bucket",
    "TimelineEngine",
    "SchemaDriftError",
    "ReplayRequest",
    "ReplayResult",
    "StoredEvidenceReplayEngine",
]

