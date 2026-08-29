"""Tests for recommendation catalogue definitions and invariants (§F.10, P5.11).

Verifies that:
- Every catalogue entry has RiskTier INVESTIGATE or SAFE_DIAGNOSTIC (no mutating tiers).
- Every catalogue template text passes the §H language discipline lint.
- All entries have unique recommendation IDs and non-empty predicate IDs.
"""
from __future__ import annotations

import pytest

from cortex_v1.presentation.templates import TEMPLATES
from cortex_v1.reasoning.claims import check_language_violations
from cortex_v1.recommendations.catalogue import RECOMMENDATION_CATALOGUE
from cortex_v1.recommendations.contracts import (
    Reversibility,
    RiskTier,
)


@pytest.mark.reasoning
def test_catalogue_entries_cover_minimum_required_eight() -> None:
    """The catalogue must ship at least eight entries covering master scenarios A-J."""
    assert len(RECOMMENDATION_CATALOGUE) >= 8


@pytest.mark.reasoning
def test_all_catalogue_entries_are_strictly_non_mutating() -> None:
    """Phase 5 forbids REVERSIBLE_CHANGE and DESTRUCTIVE risk tiers in the catalogue."""
    for entry in RECOMMENDATION_CATALOGUE:
        assert entry.risk_tier in (RiskTier.INVESTIGATE, RiskTier.SAFE_DIAGNOSTIC)
        assert entry.reversibility == Reversibility.NO_CHANGE


@pytest.mark.reasoning
def test_all_catalogue_templates_pass_section_h_language_lint() -> None:
    """Every catalogue template text must strictly pass the §H.1 language lint."""
    for entry in RECOMMENDATION_CATALOGUE:
        assert entry.template_id in TEMPLATES, f"Template {entry.template_id} must exist in TEMPLATES registry"
        tmpl = TEMPLATES[entry.template_id]
        assert not check_language_violations(tmpl.text), f"Template {entry.template_id} violates §H language lint: {tmpl.text}"


@pytest.mark.reasoning
def test_catalogue_recommendation_ids_are_unique() -> None:
    """All catalogue entries must have distinct RecommendationIds."""
    ids = [entry.recommendation_id for entry in RECOMMENDATION_CATALOGUE]
    assert len(ids) == len(set(ids))


@pytest.mark.reasoning
def test_all_catalogue_entries_have_valid_parameters() -> None:
    """All entries have valid positive staleness and non-empty predicates."""
    for entry in RECOMMENDATION_CATALOGUE:
        assert entry.staleness_seconds > 0
        assert len(entry.predicate_ids) >= 1
        assert entry.min_confidence_band in ("none", "low", "medium", "high")
