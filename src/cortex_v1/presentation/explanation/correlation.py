"""Correlation candidate pairing and integer scoring (§F.3.3, §F.4).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from cortex_v1.presentation.contracts import Claim, EpistemicLevel

__all__ = [
    "CorrelatableFact",
    "score_correlation_pair",
    "correlate_facts",
]

_CORTEX_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


@dataclass(frozen=True, slots=True)
class CorrelatableFact:
    claim: Claim
    occurred_at_utc: datetime
    actor_pid: int | None
    actor_start_time: str | None
    resource_id: str | None


def score_correlation_pair(
    a: CorrelatableFact,
    b: CorrelatableFact,
    *,
    recurrence_count: int = 0,
    window_adequate: bool = True,
) -> tuple[int, str | None]:
    """Calculate integer correlation score (0..12) and direction relation between two facts."""
    # 1. Identity overlap check (mandatory gate)
    same_actor = (
        a.actor_pid is not None
        and b.actor_pid is not None
        and a.actor_pid == b.actor_pid
        and a.actor_start_time == b.actor_start_time
    )
    same_resource = (
        a.resource_id is not None
        and b.resource_id is not None
        and a.resource_id == b.resource_id
    )

    if same_actor:
        identity_score = 3
    elif same_resource:
        identity_score = 1
    else:
        # Time proximity alone never correlates! Pair is discarded.
        return 0, None

    # 2. Temporal proximity in whole seconds
    delta_seconds = int(abs((b.occurred_at_utc - a.occurred_at_utc).total_seconds()))
    if delta_seconds <= 2:
        temporal_score = 3
    elif delta_seconds <= 10:
        temporal_score = 2
    elif delta_seconds <= 60:
        temporal_score = 1
    else:
        temporal_score = 0

    # 3. Direction clarity and relation
    if a.occurred_at_utc < b.occurred_at_utc:
        relation = "precedes"
        direction_score = 2 if delta_seconds >= 1 else 1
    elif a.occurred_at_utc > b.occurred_at_utc:
        relation = "follows"
        direction_score = 2 if delta_seconds >= 1 else 1
    else:
        relation = "co_occurs"
        direction_score = 0

    # 4. Recurrence support
    if recurrence_count >= 3:
        recurrence_score = 3
    elif recurrence_count in (1, 2):
        recurrence_score = 2
    elif window_adequate:
        recurrence_score = 1
    else:
        recurrence_score = 0

    # 5. Data quality
    data_quality_score = 1

    total_score = (
        identity_score
        + temporal_score
        + direction_score
        + recurrence_score
        + data_quality_score
    )

    return total_score, relation


def correlate_facts(
    facts: list[CorrelatableFact],
    *,
    min_score: int = 4,
    max_correlations: int = 10,
    recurrence_count: int = 0,
    window_adequate: bool = True,
) -> tuple[Claim, ...]:
    """Derive correlation claims from facts, ordered by (score DESC, first_seen_utc ASC, correlation_id ASC)."""
    candidates: list[tuple[int, datetime, str, Claim]] = []

    for i in range(len(facts)):
        for j in range(i + 1, len(facts)):
            fa = facts[i]
            fb = facts[j]
            score, relation = score_correlation_pair(
                fa, fb, recurrence_count=recurrence_count, window_adequate=window_adequate
            )
            if score < min_score or relation is None:
                continue

            # Deterministic UUID5 for correlation_id
            sorted_fact_ids = sorted([fa.claim.claim_id, fb.claim.claim_id])
            canonical_key = f"{sorted_fact_ids[0]}:{sorted_fact_ids[1]}:{relation}"
            corr_uuid = uuid.uuid5(_CORTEX_NAMESPACE, canonical_key)
            correlation_id = f"corr-{corr_uuid.hex[:12]}"

            first_seen = min(fa.occurred_at_utc, fb.occurred_at_utc)

            # Build correlation Claim
            evidence_refs = tuple(sorted(set(fa.claim.evidence_refs + fb.claim.evidence_refs)))
            corr_claim = Claim(
                claim_id=correlation_id,
                level=EpistemicLevel.CORRELATED,
                template_id="C_PRECEDED" if relation == "precedes" else "C_CO_OCCURRED",
                slots=(
                    ("a", fa.claim.claim_id),
                    ("b", fb.claim.claim_id),
                    ("seconds", str(int(abs((fb.occurred_at_utc - fa.occurred_at_utc).total_seconds())))),
                ),
                evidence_refs=evidence_refs,
                relation=relation,
                alternatives=(),
                score=score,
                actor_label=fa.claim.actor_label or fb.claim.actor_label,
            )

            candidates.append((score, first_seen, correlation_id, corr_claim))

    # Total order: (score DESC, first_seen_utc ASC, correlation_id ASC)
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    capped = candidates[:max_correlations]
    return tuple(c[3] for c in capped)
