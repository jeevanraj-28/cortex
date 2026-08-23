"""Cortex Presentation Subsystem (Phase 4).

Contracts, view models, formatters, templates, and pure rendering builders.
"""
from __future__ import annotations

from cortex_v1.presentation.contracts import (
    Claim,
    CoverageBanner,
    EpistemicLevel,
    EvidenceChip,
    Explanation,
    MissingReason,
    PanelState,
    Quantity,
    ReferenceResolution,
)
from cortex_v1.presentation.epistemics import (
    ConfidenceBand,
    PolicyContext,
    apply_policy,
    calculate_rubric_score,
    score_to_confidence_band,
)
from cortex_v1.presentation.formatting import format_quantity
from cortex_v1.presentation.sanitize import sanitize_display
from cortex_v1.presentation.templates import (
    TEMPLATES,
    Template,
    TemplateId,
    render_template,
)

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
    "ConfidenceBand",
    "PolicyContext",
    "apply_policy",
    "calculate_rubric_score",
    "score_to_confidence_band",
    "format_quantity",
    "sanitize_display",
    "TemplateId",
    "Template",
    "TEMPLATES",
    "render_template",
]


