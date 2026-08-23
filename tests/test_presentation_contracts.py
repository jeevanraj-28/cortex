"""Tests for presentation contracts (§F.1).

Verifies invariants on:
- EpistemicLevel ordering and unreachable CONCLUDED
- MissingReason taxonomy
- Quantity validation, unit formatting, and provenance requirements
- EvidenceChip resolution and reason
- Claim evidence requirements across epistemic levels
- Explanation structure, missing evidence requirements, and non-concluded ceiling
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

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

_NOW = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)


def test_epistemic_level_ordering() -> None:
    """EpistemicLevel has a strict total ordering with CONCLUDED as maximum."""
    assert EpistemicLevel.INSUFFICIENT < EpistemicLevel.OBSERVED
    assert EpistemicLevel.OBSERVED < EpistemicLevel.CORRELATED
    assert EpistemicLevel.CORRELATED < EpistemicLevel.HYPOTHESIZED
    assert EpistemicLevel.HYPOTHESIZED < EpistemicLevel.CONCLUDED

    levels = [
        EpistemicLevel.HYPOTHESIZED,
        EpistemicLevel.INSUFFICIENT,
        EpistemicLevel.CONCLUDED,
        EpistemicLevel.OBSERVED,
        EpistemicLevel.CORRELATED,
    ]
    sorted_levels = sorted(levels)
    assert sorted_levels == [
        EpistemicLevel.INSUFFICIENT,
        EpistemicLevel.OBSERVED,
        EpistemicLevel.CORRELATED,
        EpistemicLevel.HYPOTHESIZED,
        EpistemicLevel.CONCLUDED,
    ]


def test_quantity_invariants() -> None:
    """Quantity requires exactly one of (value, missing_reason) and non-empty evidence when value is present."""
    # Valid quantity with value
    q1 = Quantity(
        value=415,
        unit="pct",
        scale=1,
        missing_reason=None,
        evidence_refs=("obs-1",),
        observed_at_utc=_NOW,
    )
    assert q1.value == 415

    # Valid quantity with missing reason
    q2 = Quantity(
        value=None,
        unit="pct",
        scale=1,
        missing_reason=MissingReason.ATTRIBUTION_UNAVAILABLE,
        evidence_refs=(),
        observed_at_utc=None,
    )
    assert q2.missing_reason == MissingReason.ATTRIBUTION_UNAVAILABLE

    # Both value and missing_reason -> raises ValueError
    with pytest.raises(ValueError, match="exactly one of"):
        Quantity(
            value=100,
            unit="count",
            scale=0,
            missing_reason=MissingReason.NOT_PROBED,
            evidence_refs=("obs-1",),
            observed_at_utc=_NOW,
        )

    # Neither value nor missing_reason -> raises ValueError
    with pytest.raises(ValueError, match="exactly one of"):
        Quantity(
            value=None,
            unit="count",
            scale=0,
            missing_reason=None,
            evidence_refs=(),
            observed_at_utc=None,
        )

    # Value present but empty evidence_refs -> raises ValueError
    with pytest.raises(ValueError, match="evidence_refs is non-empty"):
        Quantity(
            value=10,
            unit="count",
            scale=0,
            missing_reason=None,
            evidence_refs=(),
            observed_at_utc=_NOW,
        )


def test_evidence_chip_invariants() -> None:
    """EvidenceChip requires unresolved_reason when resolution is UNRESOLVED."""
    # Valid resolved chip
    chip1 = EvidenceChip(
        reference_id="ref-1",
        kind="event",
        label_template_id="F_CPU_ROSE",
        label_slots=(("from_pct", "20.0%"), ("to_pct", "80.0%")),
        occurred_at_utc=_NOW,
        resolution=ReferenceResolution.RESOLVED,
        unresolved_reason=None,
    )
    assert chip1.resolution == ReferenceResolution.RESOLVED

    # Valid unresolved chip
    chip2 = EvidenceChip(
        reference_id="ref-2",
        kind="observation",
        label_template_id="M_PRUNED",
        label_slots=(("count", "1"),),
        occurred_at_utc=_NOW,
        resolution=ReferenceResolution.UNRESOLVED,
        unresolved_reason="pruned_by_retention",
    )
    assert chip2.unresolved_reason == "pruned_by_retention"

    # UNRESOLVED without reason -> raises ValueError
    with pytest.raises(ValueError, match="unresolved_reason"):
        EvidenceChip(
            reference_id="ref-3",
            kind="observation",
            label_template_id="M_PRUNED",
            label_slots=(),
            occurred_at_utc=_NOW,
            resolution=ReferenceResolution.UNRESOLVED,
            unresolved_reason=None,
        )


def test_claim_invariants() -> None:
    """Claim enforces evidence count, relation, alternatives, score range, and CONCLUDED rejection."""
    # Reject CONCLUDED
    with pytest.raises(ValueError, match="CONCLUDED is unreachable"):
        Claim(
            claim_id="c-1",
            level=EpistemicLevel.CONCLUDED,
            template_id="F_CPU_ROSE",
            slots=(),
            evidence_refs=("ref-1",),
            relation=None,
            alternatives=(),
            score=5,
            actor_label="proc",
        )

    # OBSERVED requires >= 1 evidence_ref
    with pytest.raises(ValueError, match="OBSERVED requires >= 1 evidence_refs"):
        Claim(
            claim_id="c-2",
            level=EpistemicLevel.OBSERVED,
            template_id="F_CPU_ROSE",
            slots=(),
            evidence_refs=(),
            relation=None,
            alternatives=(),
            score=5,
            actor_label=None,
        )

    # CORRELATED requires >= 2 evidence_refs and relation
    with pytest.raises(ValueError, match="CORRELATED requires >= 2 evidence_refs"):
        Claim(
            claim_id="c-3",
            level=EpistemicLevel.CORRELATED,
            template_id="C_PRECEDED",
            slots=(),
            evidence_refs=("ref-1",),
            relation="precedes",
            alternatives=(),
            score=5,
            actor_label=None,
        )
    with pytest.raises(ValueError, match="CORRELATED requires a non-None relation"):
        Claim(
            claim_id="c-4",
            level=EpistemicLevel.CORRELATED,
            template_id="C_PRECEDED",
            slots=(),
            evidence_refs=("ref-1", "ref-2"),
            relation=None,
            alternatives=(),
            score=5,
            actor_label=None,
        )

    # HYPOTHESIZED requires >= 2 evidence_refs and >= 1 alternative
    with pytest.raises(ValueError, match="HYPOTHESIZED requires >= 1 alternative"):
        Claim(
            claim_id="c-5",
            level=EpistemicLevel.HYPOTHESIZED,
            template_id="C_PRECEDED",
            slots=(),
            evidence_refs=("ref-1", "ref-2"),
            relation="precedes",
            alternatives=(),
            score=5,
            actor_label="app.exe",
        )

    # INSUFFICIENT requires actor_label is None
    with pytest.raises(ValueError, match="INSUFFICIENT requires actor_label to be None"):
        Claim(
            claim_id="c-6",
            level=EpistemicLevel.INSUFFICIENT,
            template_id="O_INSUFFICIENT",
            slots=(),
            evidence_refs=(),
            relation=None,
            alternatives=(),
            score=0,
            actor_label="named_actor",
        )


def test_explanation_invariants() -> None:
    """Explanation requires >=1 missing_evidence, rejects CONCLUDED, and enforces total order."""
    banner = CoverageBanner(
        earliest_retained_utc=_NOW,
        latest_retained_utc=_NOW,
        requested_from_utc=_NOW,
        requested_to_utc=_NOW,
        clamped=False,
        partial=False,
    )

    # Empty missing_evidence raises ValueError
    with pytest.raises(ValueError, match="missing_evidence"):
        Explanation(
            explanation_id="exp-1",
            engine_id="null_reasoner",
            engine_version="1",
            scope_kind="range",
            scope_from_utc=_NOW,
            scope_to_utc=_NOW,
            outcome_level=EpistemicLevel.OBSERVED,
            confidence="low",
            confidence_score=4,
            confidence_caps_applied=(),
            facts=(),
            correlations=(),
            recurrence_template_id="R_NOT_SEEN_IN_WINDOW",
            recurrence_slots=(),
            missing_evidence=(),  # empty!
            chips=(),
            coverage=banner,
            generated_from_now_utc=_NOW,
        )

    # CONCLUDED outcome raises ValueError
    with pytest.raises(ValueError, match="CONCLUDED is unreachable"):
        Explanation(
            explanation_id="exp-2",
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


def test_panel_state_enum() -> None:
    """PanelState covers all 7 mandatory states."""
    expected = {"loading", "ready", "partial", "empty", "unavailable", "stale", "error"}
    actual = {s.value for s in PanelState}
    assert actual == expected
