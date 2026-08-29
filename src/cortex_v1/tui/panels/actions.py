"""Actions presentation panel for Cortex TUI (§F.14, P5.15).

TRUST: Pure presentation logic. Zero direct database/storage imports.
"""
from __future__ import annotations

from typing import Sequence

from cortex_v1.actions.contracts import ActionProposal
from cortex_v1.recommendations.contracts import RiskTier

__all__ = [
    "ActionsPanel",
    "render_action_line",
]

_TIER_GLYPHS = {
    RiskTier.INVESTIGATE.value: "●",
    RiskTier.SAFE_DIAGNOSTIC.value: "◈",
    RiskTier.REVERSIBLE_CHANGE.value: "▲",
    RiskTier.DESTRUCTIVE.value: "■",
}


def render_action_line(proposal: ActionProposal) -> str:
    """Render a single ActionProposal line for terminal/TUI display."""
    glyph = _TIER_GLYPHS.get(proposal.risk_tier.value, "○")
    ev_str = ", ".join(proposal.evidence_ids)
    return (
        f"{glyph} [{proposal.risk_tier.value.upper()}] "
        f"{proposal.action_type.value} ({proposal.proposal_id}) "
        f"by {proposal.actor} (cited: {ev_str})"
    )


class ActionsPanel:
    """TUI Panel rendering controlled action proposals and audit status."""

    def render(self, proposals: Sequence[ActionProposal] = ()) -> str:
        """Render multi-line presentation buffer."""
        if not proposals:
            return "── ACTIONS ──────────────────────────────────────────\n  No action proposals available.\n"

        lines = ["── ACTIONS ──────────────────────────────────────────"]
        for p in proposals:
            lines.append(f"  {render_action_line(p)}")
        return "\n".join(lines) + "\n"
