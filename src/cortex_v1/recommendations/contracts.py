"""Recommendation contracts and types (§F.10).

TRUST: Fully trusted domain contracts defining risk tiers, reversibility, and template bindings.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__ = [
    "Recommendation",
    "RecommendationId",
    "RecommendationTemplate",
    "Reversibility",
    "RiskTier",
]


class RiskTier(str, Enum):
    """Bounded risk tier for recommendation actions (§F.10)."""

    INVESTIGATE = "investigate"  # look at something; changes nothing
    SAFE_DIAGNOSTIC = "safe_diagnostic"  # collect more data; changes nothing
    REVERSIBLE_CHANGE = "reversible_change"  # declared, NOT shipped in Phase 5
    DESTRUCTIVE = "destructive"  # declared, NOT shipped in Phase 5


class Reversibility(str, Enum):
    """Reversibility classification for recommendation actions (§F.10)."""

    NO_CHANGE = "no_change"
    REVERSIBLE = "reversible"
    IRREVERSIBLE = "irreversible"


class RecommendationId(str, Enum):
    """Closed enumeration of all recognized recommendation identifiers (§F.10)."""

    INSPECT_CO_OCCURRING_PROCESS = "rec_inspect_co_occurring_process"
    INSPECT_DISK_QUEUE_WINDOW = "rec_inspect_disk_queue_window"
    INSPECT_NEW_SERVICE = "rec_inspect_new_service"
    COMPARE_PREVIOUS_OCCURRENCE = "rec_compare_previous_occurrence"
    COLLECT_DIAGNOSTIC_BUNDLE = "rec_collect_diagnostic_bundle"
    ENABLE_MISSING_OBSERVATION = "rec_enable_missing_observation"
    EXTEND_RETENTION_WINDOW = "rec_extend_retention_window"
    WIDEN_OBSERVATION_WINDOW = "rec_widen_observation_window"


@dataclass(frozen=True, slots=True)
class RecommendationTemplate:
    """Catalogued recommendation definition (§F.10)."""

    recommendation_id: RecommendationId
    template_id: str
    risk_tier: RiskTier
    reversibility: Reversibility
    predicate_ids: tuple[str, ...]  # ALL must hold
    prerequisite_capabilities: tuple[str, ...]
    min_confidence_band: str  # "none", "low", "medium", "high"
    staleness_seconds: int

    def __post_init__(self) -> None:
        if self.risk_tier not in (RiskTier.INVESTIGATE, RiskTier.SAFE_DIAGNOSTIC):
            raise ValueError(f"Phase 5 forbids mutating risk tier in catalogue: {self.risk_tier}")


@dataclass(frozen=True, slots=True)
class Recommendation:
    """Generated recommendation instance (§F.10)."""

    recommendation_id: RecommendationId
    template_id: str
    risk_tier: RiskTier
    reversibility: Reversibility
    headline: str
    rationale: str
    slots: dict[str, str]
    evidence_ids: tuple[str, ...]
    confidence_band: str
    stale: bool
    stale_reason: str | None = None

    def __post_init__(self) -> None:
        if not self.evidence_ids:
            raise ValueError("Recommendation must carry at least one evidence ID")
        if self.risk_tier not in (RiskTier.INVESTIGATE, RiskTier.SAFE_DIAGNOSTIC):
            raise ValueError(f"Phase 5 forbids mutating risk tier: {self.risk_tier}")
