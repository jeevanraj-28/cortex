"""Tests for TUI recommendations panel (§F.10, §F.15.2, P5.12)."""
from __future__ import annotations

import pytest

from cortex_v1.core.storage.repositories.recommendation_repository import RecommendationRecord
from cortex_v1.recommendations.contracts import (
    RecommendationId,
    Reversibility,
    RiskTier,
)
from cortex_v1.tui.panels.recommendations import (
    RecommendationsPanel,
    render_recommendation_line,
)


@pytest.mark.reasoning
def test_render_recommendation_line_formatting() -> None:
    """Recommendation line includes risk tier, glyph, headline, and evidence count."""
    record = RecommendationRecord(
        recommendation_row_id="rec-0001",
        recommendation_id=RecommendationId.INSPECT_CO_OCCURRING_PROCESS.value,
        request_id="req-1",
        created_at_utc="2026-08-28T11:50:00.000000Z",
        package_fingerprint="fp-1",
        risk_tier=RiskTier.INVESTIGATE.value,
        reversibility=Reversibility.NO_CHANGE.value,
        template_id="REC_INSPECT_PROCESS",
        slots={"process_name": "worker.exe"},
        evidence_ids=("ev-0001",),
        confidence_band="low",
        stale_after_utc="2026-08-28T12:50:00.000000Z",
    )

    line = render_recommendation_line(record, is_stale=False, width=80)
    assert "INVESTIGATE" in line
    assert "worker.exe" in line
    assert "ev-0001" in line or "[1 ev]" in line or "ev: 1" in line


@pytest.mark.reasoning
def test_render_recommendation_line_shows_stale_badge() -> None:
    """When stale, a visible STALE marker is rendered."""
    record = RecommendationRecord(
        recommendation_row_id="rec-0001",
        recommendation_id=RecommendationId.INSPECT_CO_OCCURRING_PROCESS.value,
        request_id="req-1",
        created_at_utc="2026-08-28T11:50:00.000000Z",
        package_fingerprint="fp-1",
        risk_tier=RiskTier.INVESTIGATE.value,
        reversibility=Reversibility.NO_CHANGE.value,
        template_id="REC_INSPECT_PROCESS",
        slots={"process_name": "worker.exe"},
        evidence_ids=("ev-0001",),
        confidence_band="low",
        stale_after_utc="2026-08-28T12:50:00.000000Z",
    )

    line = render_recommendation_line(record, is_stale=True, width=80)
    assert "STALE" in line


@pytest.mark.reasoning
def test_tui_recommendations_panel_degrades_when_store_unavailable() -> None:
    """When store is None/unavailable, panel renders graceful degradation message."""
    panel = RecommendationsPanel(items=None)
    content = panel.render(width=80, height=20)
    assert "unavailable" in content.lower() or "no storage" in content.lower()

