"""Epistemic policy engine, confidence rubric, and hard caps (§F.5, §F.6).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from cortex_v1.presentation.contracts import Claim, EpistemicLevel, Explanation

__all__ = [
    "ConfidenceBand",
    "calculate_rubric_score",
    "score_to_confidence_band",
    "PolicyContext",
    "apply_policy",
]


class ConfidenceBand(StrEnum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, ConfidenceBand):
            return NotImplemented
        order = {ConfidenceBand.NONE: 0, ConfidenceBand.LOW: 1, ConfidenceBand.MEDIUM: 2, ConfidenceBand.HIGH: 3}
        return order[self] < order[other]

    def __le__(self, other: object) -> bool:
        if not isinstance(other, ConfidenceBand):
            return NotImplemented
        order = {ConfidenceBand.NONE: 0, ConfidenceBand.LOW: 1, ConfidenceBand.MEDIUM: 2, ConfidenceBand.HIGH: 3}
        return order[self] <= order[other]

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, ConfidenceBand):
            return NotImplemented
        order = {ConfidenceBand.NONE: 0, ConfidenceBand.LOW: 1, ConfidenceBand.MEDIUM: 2, ConfidenceBand.HIGH: 3}
        return order[self] > order[other]

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, ConfidenceBand):
            return NotImplemented
        order = {ConfidenceBand.NONE: 0, ConfidenceBand.LOW: 1, ConfidenceBand.MEDIUM: 2, ConfidenceBand.HIGH: 3}
        return order[self] >= order[other]


def calculate_rubric_score(
    evidence_breadth: int,
    temporal_tightness: int,
    recurrence: int,
    coverage_completeness: int,
    capability_completeness: int,
) -> int:
    """Calculate integer rubric score (0..15) from 5 sub-scores (0..3 each)."""
    sub_scores = [
        evidence_breadth,
        temporal_tightness,
        recurrence,
        coverage_completeness,
        capability_completeness,
    ]
    for s in sub_scores:
        if not (0 <= s <= 3):
            raise ValueError(f"sub-score must be in 0..3, got {s}")
    return sum(sub_scores)


def score_to_confidence_band(score: int) -> ConfidenceBand:
    """Map integer rubric score (0..15) to ordinal ConfidenceBand."""
    if score <= 3:
        return ConfidenceBand.NONE
    if score <= 7:
        return ConfidenceBand.LOW
    if score <= 11:
        return ConfidenceBand.MEDIUM
    return ConfidenceBand.HIGH


@dataclass(frozen=True, slots=True)
class PolicyContext:
    has_unattributed_core_fact: bool = False
    has_unavailable_capability: bool = False
    is_coverage_partial_or_clamped: bool = False
    evidence_kinds_count: int = 1
    has_stated_alternatives: bool = False
    is_heavily_truncated: bool = False  # > 10% events truncated
    is_recurrence_unknown: bool = False


def _strip_actor_labels(claims: tuple[Claim, ...]) -> tuple[Claim, ...]:
    """Strip actor_label from all claims for INSUFFICIENT evidence outcomes."""
    stripped: list[Claim] = []
    for c in claims:
        if c.actor_label is not None:
            stripped.append(
                Claim(
                    claim_id=c.claim_id,
                    level=EpistemicLevel.INSUFFICIENT,
                    template_id=c.template_id,
                    slots=c.slots,
                    evidence_refs=c.evidence_refs,
                    relation=c.relation,
                    alternatives=c.alternatives,
                    score=c.score,
                    actor_label=None,
                )
            )
        else:
            stripped.append(c)
    return tuple(stripped)


def apply_policy(candidate: Explanation, context: PolicyContext) -> Explanation:
    """Apply epistemic hard caps, enforcing the downgrade-only invariant."""
    if candidate.outcome_level == EpistemicLevel.CONCLUDED:
        raise ValueError("CONCLUDED is unreachable in Phase 4")

    level = candidate.outcome_level
    current_band = ConfidenceBand(candidate.confidence)
    caps_applied = list(candidate.confidence_caps_applied)

    # 1. Attribution Cap
    if context.has_unattributed_core_fact:
        if level > EpistemicLevel.CORRELATED:
            level = EpistemicLevel.CORRELATED
        if current_band > ConfidenceBand.LOW:
            current_band = ConfidenceBand.LOW
        if "CAP_NO_ATTRIBUTION" not in caps_applied:
            caps_applied.append("CAP_NO_ATTRIBUTION")

    # 2. Capability Cap
    if context.has_unavailable_capability:
        if current_band > ConfidenceBand.LOW:
            current_band = ConfidenceBand.LOW
        if "CAP_CAPABILITY" not in caps_applied:
            caps_applied.append("CAP_CAPABILITY")

    # 3. Coverage Cap
    if context.is_coverage_partial_or_clamped:
        if current_band > ConfidenceBand.MEDIUM:
            current_band = ConfidenceBand.MEDIUM
        if "CAP_COVERAGE" not in caps_applied:
            caps_applied.append("CAP_COVERAGE")

    # 4. Single Source Cap
    if context.evidence_kinds_count <= 1 and level > EpistemicLevel.OBSERVED:
        level = EpistemicLevel.OBSERVED
        if "CAP_SINGLE_SOURCE" not in caps_applied:
            caps_applied.append("CAP_SINGLE_SOURCE")

    # 5. No Alternative Cap
    if level == EpistemicLevel.HYPOTHESIZED and not context.has_stated_alternatives:
        level = EpistemicLevel.CORRELATED
        if "CAP_NO_ALTERNATIVE" not in caps_applied:
            caps_applied.append("CAP_NO_ALTERNATIVE")

    # 6. Truncation Cap
    if context.is_heavily_truncated:
        if current_band > ConfidenceBand.LOW:
            current_band = ConfidenceBand.LOW
        if "CAP_TRUNCATED" not in caps_applied:
            caps_applied.append("CAP_TRUNCATED")

    # 7. Recurrence Unknown Cap
    if context.is_recurrence_unknown:
        if current_band > ConfidenceBand.MEDIUM:
            current_band = ConfidenceBand.MEDIUM
        if "CAP_RECURRENCE_UNKNOWN" not in caps_applied:
            caps_applied.append("CAP_RECURRENCE_UNKNOWN")

    # If score <= 3 or band is NONE -> level becomes INSUFFICIENT
    if candidate.confidence_score <= 3 or current_band == ConfidenceBand.NONE:
        level = EpistemicLevel.INSUFFICIENT
        current_band = ConfidenceBand.NONE

    facts = candidate.facts
    correlations = candidate.correlations
    if level == EpistemicLevel.INSUFFICIENT:
        facts = _strip_actor_labels(facts)
        correlations = _strip_actor_labels(correlations)

    return replace(
        candidate,
        outcome_level=level,
        confidence=current_band.value,
        confidence_caps_applied=tuple(caps_applied),
        facts=facts,
        correlations=correlations,
    )
