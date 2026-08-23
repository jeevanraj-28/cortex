"""Tests for Epistemic Policy Engine, Rubric & Hard Caps (§F.5, §F.6).
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.presentation.contracts import (
    CoverageBanner,
    EpistemicLevel,
    Explanation,
    MissingReason,
)
from cortex_v1.presentation.epistemics import (
    ConfidenceBand,
    PolicyContext,
    apply_policy,
    calculate_rubric_score,
    score_to_confidence_band,
)

_NOW = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)


def _make_dummy_explanation(
    outcome_level: EpistemicLevel = EpistemicLevel.HYPOTHESIZED,
    confidence: str = "high",
    confidence_score: int = 14,
) -> Explanation:
    banner = CoverageBanner(
        earliest_retained_utc=_NOW,
        latest_retained_utc=_NOW,
        requested_from_utc=_NOW,
        requested_to_utc=_NOW,
        clamped=False,
        partial=False,
    )
    return Explanation(
        explanation_id="exp-test",
        engine_id="null_reasoner",
        engine_version="1",
        scope_kind="range",
        scope_from_utc=_NOW,
        scope_to_utc=_NOW,
        outcome_level=outcome_level,
        confidence=confidence,
        confidence_score=confidence_score,
        confidence_caps_applied=(),
        facts=(),
        correlations=(),
        recurrence_template_id="R_NOT_SEEN_IN_WINDOW",
        recurrence_slots=(),
        missing_evidence=(("process_attribution", MissingReason.ATTRIBUTION_UNAVAILABLE),),
        chips=(),
        coverage=banner,
        generated_from_now_utc=_NOW,
    )


def test_confidence_rubric_table() -> None:
    """Test boundary scoring for all 4 confidence bands (3/4, 7/8, 11/12)."""
    # 0..3 -> NONE
    assert score_to_confidence_band(0) == ConfidenceBand.NONE
    assert score_to_confidence_band(3) == ConfidenceBand.NONE

    # 4..7 -> LOW
    assert score_to_confidence_band(4) == ConfidenceBand.LOW
    assert score_to_confidence_band(7) == ConfidenceBand.LOW

    # 8..11 -> MEDIUM
    assert score_to_confidence_band(8) == ConfidenceBand.MEDIUM
    assert score_to_confidence_band(11) == ConfidenceBand.MEDIUM

    # 12..15 -> HIGH
    assert score_to_confidence_band(12) == ConfidenceBand.HIGH
    assert score_to_confidence_band(15) == ConfidenceBand.HIGH

    # Sum of 5 sub-scores
    score = calculate_rubric_score(
        evidence_breadth=3,
        temporal_tightness=3,
        recurrence=3,
        coverage_completeness=3,
        capability_completeness=3,
    )
    assert score == 15
    assert score_to_confidence_band(score) == ConfidenceBand.HIGH


def test_confidence_is_ordinal_never_numeric_in_output() -> None:
    """Confidence band values are only 'none', 'low', 'medium', 'high'."""
    valid_bands = {"none", "low", "medium", "high"}
    for s in range(16):
        band = score_to_confidence_band(s)
        assert band.value in valid_bands
        assert "%" not in band.value
        assert not band.value.replace(".", "").isdigit()


def test_cap_unavailable_capability_forces_low() -> None:
    """Capability unavailable caps confidence band to at most low."""
    exp = _make_dummy_explanation(confidence="high", confidence_score=14)
    ctx = PolicyContext(has_unavailable_capability=True)

    result = apply_policy(exp, ctx)
    assert result.confidence == "low"
    assert "CAP_CAPABILITY" in result.confidence_caps_applied


def test_cap_partial_coverage_forces_at_most_medium() -> None:
    """Partial or clamped coverage caps confidence band to at most medium."""
    exp = _make_dummy_explanation(confidence="high", confidence_score=14)
    ctx = PolicyContext(is_coverage_partial_or_clamped=True)

    result = apply_policy(exp, ctx)
    assert result.confidence == "medium"
    assert "CAP_COVERAGE" in result.confidence_caps_applied


def test_cap_missing_attribution_forces_at_most_correlated() -> None:
    """Missing attribution caps level to at most CORRELATED and band to at most low."""
    exp = _make_dummy_explanation(
        outcome_level=EpistemicLevel.HYPOTHESIZED,
        confidence="high",
        confidence_score=14,
    )
    ctx = PolicyContext(has_unattributed_core_fact=True)

    result = apply_policy(exp, ctx)
    assert result.outcome_level <= EpistemicLevel.CORRELATED
    assert result.confidence == "low"
    assert "CAP_NO_ATTRIBUTION" in result.confidence_caps_applied


def test_single_source_cannot_exceed_observed() -> None:
    """Evidence from a single source kind caps level to OBSERVED."""
    exp = _make_dummy_explanation(
        outcome_level=EpistemicLevel.HYPOTHESIZED,
        confidence="medium",
        confidence_score=10,
    )
    ctx = PolicyContext(evidence_kinds_count=1)

    result = apply_policy(exp, ctx)
    assert result.outcome_level <= EpistemicLevel.OBSERVED
    assert "CAP_SINGLE_SOURCE" in result.confidence_caps_applied


def test_policy_is_downgrade_only() -> None:
    """Property test: apply_policy can only lower or keep level and confidence band, never raise."""
    for initial_level in [
        EpistemicLevel.INSUFFICIENT,
        EpistemicLevel.OBSERVED,
        EpistemicLevel.CORRELATED,
        EpistemicLevel.HYPOTHESIZED,
    ]:
        for initial_band in [
            ConfidenceBand.NONE,
            ConfidenceBand.LOW,
            ConfidenceBand.MEDIUM,
            ConfidenceBand.HIGH,
        ]:
            exp = _make_dummy_explanation(
                outcome_level=initial_level,
                confidence=initial_band.value,
            )
            # Apply all possible constraint configurations
            ctx = PolicyContext(
                has_unattributed_core_fact=True,
                has_unavailable_capability=True,
                is_coverage_partial_or_clamped=True,
                evidence_kinds_count=1,
            )
            res = apply_policy(exp, ctx)
            assert res.outcome_level <= initial_level
            res_band = ConfidenceBand(res.confidence)
            assert res_band <= initial_band


def test_concluded_is_unreachable() -> None:
    """CONCLUDED input raises ValueError."""
    # Attempting to pass CONCLUDED outcome level raises ValueError
    banner = CoverageBanner(
        earliest_retained_utc=_NOW,
        latest_retained_utc=_NOW,
        requested_from_utc=_NOW,
        requested_to_utc=_NOW,
        clamped=False,
        partial=False,
    )
    # Even constructing Explanation with CONCLUDED raises ValueError
    with pytest.raises(ValueError, match="CONCLUDED is unreachable"):
        Explanation(
            explanation_id="exp-concluded",
            engine_id="null_reasoner",
            engine_version="1",
            scope_kind="range",
            scope_from_utc=_NOW,
            scope_to_utc=_NOW,
            outcome_level=EpistemicLevel.CONCLUDED,
            confidence="high",
            confidence_score=15,
            confidence_caps_applied=(),
            facts=(),
            correlations=(),
            recurrence_template_id="R_SEEN_BEFORE",
            recurrence_slots=(),
            missing_evidence=(("process_attribution", MissingReason.ATTRIBUTION_UNAVAILABLE),),
            chips=(),
            coverage=banner,
            generated_from_now_utc=_NOW,
        )


def test_insufficient_evidence_names_no_candidate() -> None:
    """When outcome is INSUFFICIENT, confidence is 'none' and no actor label is carried."""
    exp = _make_dummy_explanation(
        outcome_level=EpistemicLevel.OBSERVED,
        confidence="low",
        confidence_score=3,
    )
    ctx = PolicyContext()  # Score <= 3 forces INSUFFICIENT

    res = apply_policy(exp, ctx)
    assert res.outcome_level == EpistemicLevel.INSUFFICIENT
    assert res.confidence == "none"
    for f in res.facts:
        assert f.actor_label is None
    for c in res.correlations:
        assert c.actor_label is None
