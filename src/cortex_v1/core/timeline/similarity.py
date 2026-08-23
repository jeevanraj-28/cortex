"""Deterministic integer-only episode similarity scoring (§F.12).

Scoring rules:
  +40     same primary actor image name
  +0..25  event-type Jaccard overlap, bucketed into 6 integer steps
  +0..20  shared detection rule_ids, bucketed into 5 integer steps
  +15     same duration bucket (<10s, <60s, <300s, <1800s, >=1800s)

Floats are strictly prohibited to ensure cross-platform replay determinism.
"""
from __future__ import annotations

from collections.abc import Set
from typing import Any

from cortex_v1.core.timeline.contracts import (
    EpisodeSimilarity,
    EpisodeSimilarityBand,
)

__all__ = ["calculate_episode_similarity", "duration_bucket"]


def duration_bucket(duration_seconds: float) -> int:
    """Map duration to an integer bucket index [0..4].

    0: < 10s
    1: < 60s
    2: < 300s
    3: < 1800s
    4: >= 1800s
    """
    if duration_seconds < 10.0:
        return 0
    if duration_seconds < 60.0:
        return 1
    if duration_seconds < 300.0:
        return 2
    if duration_seconds < 1800.0:
        return 3
    return 4


def _jaccard_steps_25(set_a: Set[Any], set_b: Set[Any]) -> int:
    """Compute Jaccard overlap bucketed into 6 integer steps: 0, 5, 10, 15, 20, 25."""
    union = set_a | set_b
    if not union:
        return 0
    intersection = set_a & set_b
    # Use integer cross-multiplication to avoid float division
    # overlap = len(intersection) / len(union)
    inter_len = len(intersection)
    union_len = len(union)

    if inter_len == 0:
        return 0
    if inter_len * 5 <= union_len * 1:  # <= 0.20
        return 5
    if inter_len * 5 <= union_len * 2:  # <= 0.40
        return 10
    if inter_len * 5 <= union_len * 3:  # <= 0.60
        return 15
    if inter_len * 5 <= union_len * 4:  # <= 0.80
        return 20
    return 25


def _jaccard_steps_20(set_a: Set[Any], set_b: Set[Any]) -> int:
    """Compute Jaccard overlap bucketed into 5 integer steps: 0, 5, 10, 15, 20."""
    union = set_a | set_b
    if not union:
        return 0
    intersection = set_a & set_b
    inter_len = len(intersection)
    union_len = len(union)

    if inter_len == 0:
        return 0
    if inter_len * 4 <= union_len * 1:  # <= 0.25
        return 5
    if inter_len * 4 <= union_len * 2:  # <= 0.50
        return 10
    if inter_len * 4 <= union_len * 3:  # <= 0.75
        return 15
    return 20


def calculate_episode_similarity(
    *,
    target_episode_id: str,
    target_primary_actor: str | None,
    target_event_types: Set[str],
    target_rule_ids: Set[str],
    target_duration_seconds: float,
    candidate_episode_id: str,
    candidate_primary_actor: str | None,
    candidate_event_types: Set[str],
    candidate_rule_ids: Set[str],
    candidate_duration_seconds: float,
) -> EpisodeSimilarity:
    """Calculate integer similarity score between target episode and a candidate episode."""
    # 1. Primary actor match: +40
    actor_match = False
    actor_score = 0
    if target_primary_actor and candidate_primary_actor:
        if target_primary_actor.strip().lower() == candidate_primary_actor.strip().lower():
            actor_match = True
            actor_score = 40

    # 2. Event type overlap: +0..25
    event_type_score = _jaccard_steps_25(target_event_types, candidate_event_types)

    # 3. Shared detection rules: +0..20
    rules_score = _jaccard_steps_20(target_rule_ids, candidate_rule_ids)

    # 4. Duration bucket match: +15
    dur_score = 0
    if duration_bucket(target_duration_seconds) == duration_bucket(candidate_duration_seconds):
        dur_score = 15

    total_score = actor_score + event_type_score + rules_score + dur_score

    if total_score >= 70:
        band = EpisodeSimilarityBand.STRONG
    elif total_score >= 40:
        band = EpisodeSimilarityBand.MODERATE
    else:
        band = EpisodeSimilarityBand.WEAK

    return EpisodeSimilarity(
        episode_id=candidate_episode_id,
        score=total_score,
        band=band,
        primary_actor_match=actor_match,
        event_type_jaccard_score=event_type_score,
        shared_rules_score=rules_score,
        duration_bucket_score=dur_score,
    )
