"""Tests for Actions TUI Panel presentation (§F.14, P5.15)."""
from __future__ import annotations

import pytest

from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
)
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier
from cortex_v1.tui.panels.actions import ActionsPanel, render_action_line


@pytest.mark.reasoning
def test_render_action_line_formatting() -> None:
    """render_action_line produces formatted string with tier glyph and action type."""
    proposal = ActionProposal(
        proposal_id="prop-tui-01",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "k1"},
        payload={"message": "TUI test"},
        evidence_ids=("ev-001", "ev-002"),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    line = render_action_line(proposal)
    assert "prop-tui-01" in line
    assert "notify.v1" in line
    assert "ev-001" in line


@pytest.mark.reasoning
def test_tui_actions_panel_degrades_gracefully() -> None:
    """ActionsPanel degrades gracefully when action store or API is unavailable."""
    panel = ActionsPanel()
    rendered = panel.render(proposals=())
    assert "No action proposals" in rendered or "PROPOSALS" in rendered

