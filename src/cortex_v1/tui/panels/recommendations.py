"""Recommendations TUI panel and line renderer (§F.10, §F.15.2, P5.12).

TRUST: Pure presentation layer. Never imports sqlite3, storage, or clocks directly.
"""
from __future__ import annotations

from typing import Any, Sequence

from cortex_v1.presentation.sanitize import sanitize_display
from cortex_v1.presentation.templates import render_template
from cortex_v1.recommendations.contracts import RiskTier

__all__ = [
    "RecommendationsPanel",
    "render_recommendation_line",
]

_TIER_GLYPHS = {
    RiskTier.INVESTIGATE.value: "●",
    RiskTier.SAFE_DIAGNOSTIC.value: "◈",
}


def render_recommendation_line(
    record: Any,
    *,
    is_stale: bool = False,
    width: int = 80,
) -> str:
    """Render a single recommendation line for TUI display."""
    risk_tier = getattr(record, "risk_tier", "investigate")
    glyph = _TIER_GLYPHS.get(risk_tier, "○")
    tier_label = risk_tier.upper()
    stale_tag = " [STALE]" if is_stale else ""
    evidence_ids = getattr(record, "evidence_ids", ())
    ev_count = len(evidence_ids)
    ev_tag = f"[{ev_count} ev]"

    template_id = getattr(record, "template_id", "")
    slots = getattr(record, "slots", {})
    try:
        raw_headline = render_template(template_id, slots)
    except Exception:
        raw_headline = getattr(record, "headline", template_id)

    headline = sanitize_display(raw_headline)

    line = f"{glyph} {tier_label}{stale_tag} {ev_tag} {headline}"
    if len(line) > width:
        return line[: width - 3] + "..."
    return line


class RecommendationsPanel:
    """Recommendations panel rendering stored recommendations with freshness and evidence tracking."""

    def __init__(self, items: Sequence[Any] | None = None) -> None:
        self._items = tuple(items) if items is not None else None

    def render(self, width: int = 80, height: int = 20) -> str:
        """Render panel content as text."""
        if self._items is None:
            return "Storage unavailable: No database connection"

        if not self._items:
            return "No recommendations available."

        lines: list[str] = [
            f"RECOMMENDATIONS ({len(self._items)})",
            "─" * min(width, 60),
        ]

        for rec in self._items[: max(1, height - 3)]:
            is_stale = getattr(rec, "is_stale", False)
            lines.append(render_recommendation_line(rec, is_stale=is_stale, width=width))

        return "\n".join(lines)
