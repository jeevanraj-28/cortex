"""Closed recommendation catalogue definitions (§F.10).

TRUST: Fully trusted catalogue of deterministic recommendations. Zero model involvement.
"""
from __future__ import annotations

from cortex_v1.presentation.templates import TemplateId
from cortex_v1.recommendations.contracts import (
    RecommendationId,
    RecommendationTemplate,
    Reversibility,
    RiskTier,
)

__all__ = [
    "RECOMMENDATION_CATALOGUE",
]

RECOMMENDATION_CATALOGUE: tuple[RecommendationTemplate, ...] = (
    # 1. Inspect co-occurring process
    RecommendationTemplate(
        recommendation_id=RecommendationId.INSPECT_CO_OCCURRING_PROCESS,
        template_id=TemplateId.REC_INSPECT_PROCESS,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_co_occurring_process",),
        prerequisite_capabilities=("process_inspection",),
        min_confidence_band="none",
        staleness_seconds=3600,
    ),
    # 2. Inspect disk-queue window
    RecommendationTemplate(
        recommendation_id=RecommendationId.INSPECT_DISK_QUEUE_WINDOW,
        template_id=TemplateId.REC_INSPECT_DISK,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_disk_pressure",),
        prerequisite_capabilities=(),
        min_confidence_band="none",
        staleness_seconds=3600,
    ),
    # 3. Inspect newly-appeared service
    RecommendationTemplate(
        recommendation_id=RecommendationId.INSPECT_NEW_SERVICE,
        template_id=TemplateId.REC_INSPECT_SERVICE,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_new_service",),
        prerequisite_capabilities=(),
        min_confidence_band="none",
        staleness_seconds=3600,
    ),
    # 4. Compare against previous occurrence of pattern
    RecommendationTemplate(
        recommendation_id=RecommendationId.COMPARE_PREVIOUS_OCCURRENCE,
        template_id=TemplateId.REC_COMPARE_PREVIOUS,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_recurrence",),
        prerequisite_capabilities=(),
        min_confidence_band="low",
        staleness_seconds=7200,
    ),
    # 5. Collect diagnostic bundle for window
    RecommendationTemplate(
        recommendation_id=RecommendationId.COLLECT_DIAGNOSTIC_BUNDLE,
        template_id=TemplateId.REC_COLLECT_DIAGNOSTIC,
        risk_tier=RiskTier.SAFE_DIAGNOSTIC,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_correlated_anomaly",),
        prerequisite_capabilities=(),
        min_confidence_band="medium",
        staleness_seconds=1800,
    ),
    # 6. Enable missing observation capability
    RecommendationTemplate(
        recommendation_id=RecommendationId.ENABLE_MISSING_OBSERVATION,
        template_id=TemplateId.REC_ENABLE_CAPABILITY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_capability_gap",),
        prerequisite_capabilities=(),
        min_confidence_band="none",
        staleness_seconds=86400,
    ),
    # 7. Extend retention window
    RecommendationTemplate(
        recommendation_id=RecommendationId.EXTEND_RETENTION_WINDOW,
        template_id=TemplateId.REC_EXTEND_RETENTION,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_retention_gap",),
        prerequisite_capabilities=(),
        min_confidence_band="none",
        staleness_seconds=86400,
    ),
    # 8. Widen observation window
    RecommendationTemplate(
        recommendation_id=RecommendationId.WIDEN_OBSERVATION_WINDOW,
        template_id=TemplateId.REC_WIDEN_WINDOW,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        predicate_ids=("has_truncated_or_sparse_window",),
        prerequisite_capabilities=(),
        min_confidence_band="none",
        staleness_seconds=3600,
    ),
)
