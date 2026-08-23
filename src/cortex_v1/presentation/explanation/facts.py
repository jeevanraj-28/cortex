"""Fact extraction and total ordering (§F.3.2).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from cortex_v1.presentation.contracts import Claim, EpistemicLevel

__all__ = [
    "RawFactCandidate",
    "extract_facts",
]


@dataclass(frozen=True, slots=True)
class RawFactCandidate:
    category: int  # 1..7 per §F.3.2
    occurred_at_utc: datetime
    item_id: str
    template_id: str
    slots: tuple[tuple[str, str], ...]
    evidence_refs: tuple[str, ...]
    actor_label: str | None
    actor_pid: int | None
    actor_start_time: str | None
    resource_id: str | None


def extract_facts(
    candidates: list[RawFactCandidate],
) -> tuple[tuple[Claim, ...], list[str]]:
    """Extract facts of record into Claim objects, totally ordered by category then (occurred_at_utc, item_id)."""
    # Sort key: (category ASC, occurred_at_utc ASC, item_id ASC)
    sorted_candidates = sorted(
        candidates,
        key=lambda c: (c.category, c.occurred_at_utc, c.item_id),
    )

    claims: list[Claim] = []
    missing_attributions: list[str] = []

    for c in sorted_candidates:
        claim_id = f"fact-{c.item_id}"
        claims.append(
            Claim(
                claim_id=claim_id,
                level=EpistemicLevel.OBSERVED,
                template_id=c.template_id,
                slots=c.slots,
                evidence_refs=c.evidence_refs,
                relation=None,
                alternatives=(),
                score=0,
                actor_label=c.actor_label,
            )
        )
        if c.actor_label is None and c.resource_id == "cpu":
            missing_attributions.append(c.item_id)

    return tuple(claims), missing_attributions
