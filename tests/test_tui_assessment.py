"""Unit tests for CURRENT ASSESSMENT panel and epistemic UI contract (§F.14, ADR-024).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.tui.viewmodels import (
    build_assessment_view,
)
from cortex_v1.tui.widgets.assessment import AssessmentPanel


def test_assessment_panel_always_shows_badge_confidence_evidence_missing() -> None:
    """Assessment panel renders epistemic level, confidence band, evidence count, and missing count (§F.14.1)."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = AssessmentPanel()

    exp_dict = {
        "claims": [{"statement": "CPU utilisation rose from 20% to 90%"}],
        "epistemic_level": "HYPOTHESIS",
        "confidence_band": "Low",
        "evidence_chips": [{"id": "obs-1"}, {"id": "evt-2"}],
        "missing_evidence": [{"reason": "unobserved"}],
    }
    vm = build_assessment_view(exp_dict, now)
    rendered = panel.render_ready(vm)

    assert "HYPOTHESIS" in rendered
    assert "Confidence: Low" in rendered
    assert "2 evidence" in rendered
    assert "1 missing" in rendered
    assert "[enter] inspect evidence" in rendered


def test_assessment_insufficient_evidence_names_no_actor() -> None:
    """When outcome is INSUFFICIENT_EVIDENCE, panel attributes NO actor (Scenario U1)."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = AssessmentPanel()

    exp_dict = {
        "claims": [],
        "epistemic_level": "INSUFFICIENT_EVIDENCE",
        "confidence_band": "Inconclusive",
        "evidence_chips": [],
        "missing_evidence": [{"reason": "unobserved"}, {"reason": "requires elevation"}],
    }
    vm = build_assessment_view(exp_dict, now)
    rendered = panel.render_ready(vm)

    assert "INSUFFICIENT EVIDENCE" in rendered
    assert "no actor identified" in rendered
    assert "pid" not in rendered.lower()
    assert "%" not in rendered  # No confidence percentage


def test_assessment_never_renders_concluded() -> None:
    """CONCLUDED is an unreachable state in Phase 4 (Scenario U10)."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = AssessmentPanel()

    exp_dict = {
        "claims": [{"statement": "Sample observation"}],
        "epistemic_level": "CONCLUDED",  # Invalid for Phase 4
        "confidence_band": "High",
        "evidence_chips": [],
        "missing_evidence": [],
    }
    vm = build_assessment_view(exp_dict, now)
    rendered = panel.render_ready(vm)

    # Must never claim CONCLUDED
    assert "CONCLUDED" not in rendered


def test_no_percentage_appears_next_to_confidence() -> None:
    """Ordinal confidence bands (Low, Medium, High) must never display percentages."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = AssessmentPanel()

    exp_dict = {
        "claims": [{"statement": "Observation"}],
        "epistemic_level": "HYPOTHESIS",
        "confidence_band": "Low",
        "evidence_chips": [{"id": "1"}],
        "missing_evidence": [],
    }
    vm = build_assessment_view(exp_dict, now)
    rendered = panel.render_ready(vm)

    assert "Confidence: Low" in rendered
    # Check that no percentage is rendered beside confidence
    assert "Confidence: Low%" not in rendered
    assert "95%" not in rendered
    assert "80%" not in rendered


def test_epistemic_badges_have_glyph_and_label() -> None:
    """Epistemic badges render with both glyph and label (§F.14.3)."""
    now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    panel = AssessmentPanel()

    vm_hyp = build_assessment_view({"epistemic_level": "HYPOTHESIS", "confidence_band": "Low"}, now)
    rendered_hyp = panel.render_ready(vm_hyp)
    assert "◇" in rendered_hyp
    assert "HYPOTHESIS" in rendered_hyp

    vm_ins = build_assessment_view({"epistemic_level": "INSUFFICIENT_EVIDENCE", "confidence_band": "Inconclusive", "missing_evidence": [{"reason": "x"}]}, now)
    rendered_ins = panel.render_ready(vm_ins)
    assert "○" in rendered_ins
    assert "INSUFFICIENT EVIDENCE" in rendered_ins


def test_assessment_snapshots_match() -> None:
    """Panel title is CURRENT ASSESSMENT per ADR-024."""
    panel = AssessmentPanel()
    assert panel.panel_title == "CURRENT ASSESSMENT"
