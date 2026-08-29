"""Recommendations module for Cortex v1.0 (§F.10).

TRUST: Closed catalogue and deterministic generator with zero model involvement.
"""
from __future__ import annotations

from cortex_v1.recommendations.catalogue import RECOMMENDATION_CATALOGUE
from cortex_v1.recommendations.contracts import (
    Recommendation,
    RecommendationId,
    RecommendationTemplate,
    Reversibility,
    RiskTier,
)
from cortex_v1.recommendations.generator import generate_recommendations
from cortex_v1.recommendations.predicates import (
    PREDICATE_REGISTRY,
    EvidencePredicate,
    evaluate_predicate,
)

__all__ = [
    "EvidencePredicate",
    "PREDICATE_REGISTRY",
    "RECOMMENDATION_CATALOGUE",
    "Recommendation",
    "RecommendationId",
    "RecommendationTemplate",
    "Reversibility",
    "RiskTier",
    "evaluate_predicate",
    "generate_recommendations",
]
