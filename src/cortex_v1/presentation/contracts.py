"""Presentation contracts and epistemic types (§F.1).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

__all__ = [
    "EpistemicLevel",
    "MissingReason",
    "ReferenceResolution",
    "Quantity",
    "EvidenceChip",
    "Claim",
    "CoverageBanner",
    "Explanation",
    "PanelState",
]


class EpistemicLevel(Enum):
    """What kind of statement this is. Ordered: each level demands strictly more evidence.

    OBSERVED      - a recorded measurement or event. >=1 direct evidence ref.
    CORRELATED    - two or more recorded items with a stated temporal/identity relation.
    HYPOTHESIZED  - a candidate account of a correlation, with >=1 stated alternative.
    CONCLUDED     - a causal claim. UNREACHABLE IN PHASE 4. Requires Phase 5 grounding.
    INSUFFICIENT  - the evidence does not support any of the above.
    """

    INSUFFICIENT = 0
    OBSERVED = 1
    CORRELATED = 2
    HYPOTHESIZED = 3
    CONCLUDED = 4

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, EpistemicLevel):
            return NotImplemented
        return self.value < other.value

    def __le__(self, other: object) -> bool:
        if not isinstance(other, EpistemicLevel):
            return NotImplemented
        return self.value <= other.value

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, EpistemicLevel):
            return NotImplemented
        return self.value > other.value

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, EpistemicLevel):
            return NotImplemented
        return self.value >= other.value


class MissingReason(Enum):
    """Why a value is absent. There is no sixth option, and none of these is zero."""

    CAPABILITY_UNSUPPORTED = "capability_unsupported"   # this OS/build cannot provide it
    CAPABILITY_UNAVAILABLE = "capability_unavailable"   # needs elevation, or probe failed
    NOT_RETAINED = "not_retained"                       # pruned or before earliest record
    NOT_YET_OBSERVED = "not_yet_observed"               # first sample not taken yet
    NOT_PROBED = "not_probed"                           # never asked for
    OBSERVATION_FAILED = "observation_failed"           # attempted, failed, counted
    ATTRIBUTION_UNAVAILABLE = "attribution_unavailable" # metric exists, owner unknown


class ReferenceResolution(Enum):
    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True)
class Quantity:
    """A displayable number with unit and provenance, or an honest absence.

    Invariants:
      - exactly one of (value, missing_reason) is not None
      - value is int or a fixed-scale int-backed value; never a bare float in an ordering key
      - unit is from the F.2.4 unit table
      - evidence_refs is non-empty when value is not None
    """

    value: int | None
    unit: str
    scale: int                      # decimal places implied by `value`; 0 means integer
    missing_reason: MissingReason | None
    evidence_refs: tuple[str, ...]
    observed_at_utc: datetime | None

    def __post_init__(self) -> None:
        has_val = self.value is not None
        has_miss = self.missing_reason is not None
        if has_val == has_miss:
            raise ValueError("Quantity requires exactly one of (value, missing_reason) to be not None")
        if has_val and len(self.evidence_refs) == 0:
            raise ValueError("Quantity evidence_refs is non-empty when value is not None")
        if self.scale < 0:
            raise ValueError("Quantity scale must be >= 0")


@dataclass(frozen=True, slots=True)
class EvidenceChip:
    """A one-interaction handle onto stored evidence."""

    reference_id: str               # opaque id accepted by GET /v1/evidence/{id}
    kind: str                       # observation | event | detection | episode | health_metric
    label_template_id: str
    label_slots: tuple[tuple[str, str], ...]   # sorted tuple of pairs; never a dict
    occurred_at_utc: datetime | None
    resolution: ReferenceResolution
    unresolved_reason: str | None    # e.g. pruned_by_retention; required when UNRESOLVED

    def __post_init__(self) -> None:
        if self.resolution == ReferenceResolution.UNRESOLVED and not self.unresolved_reason:
            raise ValueError("unresolved_reason is required when resolution is UNRESOLVED")


@dataclass(frozen=True, slots=True)
class Claim:
    """One statement Cortex is willing to make, and the evidence that permits it.

    Invariants enforced in __post_init__:
      - level != CONCLUDED                       (Phase 4)
      - level == OBSERVED     => len(evidence_refs) >= 1
      - level == CORRELATED   => len(evidence_refs) >= 2 and relation is not None
      - level == HYPOTHESIZED => len(evidence_refs) >= 2 and len(alternatives) >= 1
      - level == INSUFFICIENT => evidence_refs may be empty, actor_label MUST be None
      - score is an int in 0..12
    """

    claim_id: str
    level: EpistemicLevel
    template_id: str
    slots: tuple[tuple[str, str], ...]
    evidence_refs: tuple[str, ...]
    relation: str | None            # precedes | follows | co_occurs | same_actor | same_resource
    alternatives: tuple[str, ...]   # template ids of stated alternative accounts
    score: int
    actor_label: str | None

    def __post_init__(self) -> None:
        if self.level == EpistemicLevel.CONCLUDED:
            raise ValueError("CONCLUDED is unreachable in Phase 4")
        if self.level == EpistemicLevel.OBSERVED and len(self.evidence_refs) < 1:
            raise ValueError("OBSERVED requires >= 1 evidence_refs")
        if self.level == EpistemicLevel.CORRELATED:
            if len(self.evidence_refs) < 2:
                raise ValueError("CORRELATED requires >= 2 evidence_refs")
            if self.relation is None:
                raise ValueError("CORRELATED requires a non-None relation")
        if self.level == EpistemicLevel.HYPOTHESIZED:
            if len(self.evidence_refs) < 2:
                raise ValueError("HYPOTHESIZED requires >= 2 evidence_refs")
            if len(self.alternatives) < 1:
                raise ValueError("HYPOTHESIZED requires >= 1 alternative")
        if self.level == EpistemicLevel.INSUFFICIENT and self.actor_label is not None:
            raise ValueError("INSUFFICIENT requires actor_label to be None")
        if not (0 <= self.score <= 12):
            raise ValueError(f"score must be in 0..12, got {self.score}")


@dataclass(frozen=True, slots=True)
class CoverageBanner:
    """Rendered on every human-mode surface, first, always."""

    earliest_retained_utc: datetime | None
    latest_retained_utc: datetime | None
    requested_from_utc: datetime
    requested_to_utc: datetime
    clamped: bool
    partial: bool


@dataclass(frozen=True, slots=True)
class Explanation:
    """The deterministic output of the NullReasoner.

    Invariants:
      - len(missing_evidence) >= 1  (there is always something Cortex could not see)
      - outcome_level != CONCLUDED
      - facts, correlations and chips are each totally ordered
      - outcome_level == INSUFFICIENT => no claim carries an actor_label
    """

    explanation_id: str
    engine_id: str                  # "null_reasoner"
    engine_version: str             # "1"
    scope_kind: str                 # range | episode
    scope_from_utc: datetime
    scope_to_utc: datetime
    outcome_level: EpistemicLevel
    confidence: str                 # "none" | "low" | "medium" | "high"  (ordinal, never numeric)
    confidence_score: int           # 0..15, internal, shown only in --json / debug
    confidence_caps_applied: tuple[str, ...]
    facts: tuple[Claim, ...]
    correlations: tuple[Claim, ...]
    recurrence_template_id: str
    recurrence_slots: tuple[tuple[str, str], ...]
    missing_evidence: tuple[tuple[str, MissingReason], ...]
    chips: tuple[EvidenceChip, ...]
    coverage: CoverageBanner
    generated_from_now_utc: datetime

    def __post_init__(self) -> None:
        if len(self.missing_evidence) < 1:
            raise ValueError("Explanation missing_evidence must contain at least 1 item")
        if self.outcome_level == EpistemicLevel.CONCLUDED:
            raise ValueError("CONCLUDED is unreachable in Phase 4")
        if self.outcome_level == EpistemicLevel.INSUFFICIENT:
            for f in self.facts:
                if f.actor_label is not None:
                    raise ValueError("INSUFFICIENT explanation facts cannot carry actor_label")
            for c in self.correlations:
                if c.actor_label is not None:
                    raise ValueError("INSUFFICIENT explanation correlations cannot carry actor_label")


class PanelState(Enum):
    LOADING = "loading"
    READY = "ready"
    PARTIAL = "partial"
    EMPTY = "empty"
    UNAVAILABLE = "unavailable"
    STALE = "stale"
    ERROR = "error"
