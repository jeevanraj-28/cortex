"""AssessmentPanel widget for Cortex TUI (§F.14.2, ADR-024).
"""
from __future__ import annotations

from typing import Any

from textual.message import Message

from cortex_v1.tui.viewmodels import AssessmentViewModel
from cortex_v1.tui.widgets.base_panel import BasePanel

__all__ = ["AssessmentPanel"]

_BADGE_GLYPHS = {
    "OBSERVED": "●",
    "CORRELATED": "◈",
    "HYPOTHESIS": "◇",
    "HYPOTHESIZED": "◇",
    "INSUFFICIENT": "○",
    "INSUFFICIENT EVIDENCE": "○",
    "INSUFFICIENT_EVIDENCE": "○",
}


def _get_epistemic_badge(level: str) -> tuple[str, str]:
    norm = level.upper().replace("_", " ")
    if norm == "CONCLUDED":
        norm = "HYPOTHESIS"
    glyph = _BADGE_GLYPHS.get(norm, "◇")
    label = "INSUFFICIENT EVIDENCE" if "INSUFFICIENT" in norm else norm
    return glyph, label


class AssessmentPanel(BasePanel):
    """CURRENT ASSESSMENT panel displaying epistemic status, claims, evidence chips, and missing evidence."""

    class InspectEvidenceRequested(Message):
        """Event emitted when user requests evidence inspection via Enter key."""
        def __init__(self, references: list[dict[str, Any]]) -> None:
            super().__init__()
            self.references = references

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(title="CURRENT ASSESSMENT", id="panel-assessment", **kwargs)

    def render_ready(self, view: Any) -> str:
        if not isinstance(view, AssessmentViewModel):
            return super().render_ready(view)

        glyph, label = _get_epistemic_badge(view.epistemic_level)

        if "INSUFFICIENT" in label:
            header_line = f"{glyph} [bold red]{label}[/bold red] · 0 correlations · {view.missing_count} missing"
            lines: list[str] = [
                header_line,
                "",
                "[dim]observed[/dim]   No conclusive pattern observed across metric samples",
                f"[dim]missing[/dim]    {view.missing_count} required evidence signals were absent or unprobed",
                "           no actor identified within covered window",
            ]
            return "\n".join(lines)

        # Standard Hypothesis Assessment Block (§F.14.2)
        header_line = f"{glyph} [bold cyan]{label}[/bold cyan] · Confidence: {view.confidence_band} · {view.evidence_count} evidence · {view.missing_count} missing"
        lines = [
            f"{header_line:<50} [dim][enter] inspect evidence[/dim]",
            "",
            f"[dim]observed[/dim]   {view.hypothesis}",
            "",
            f"[dim]evidence[/dim]   [cyan]{view.evidence_count} backing references[/cyan]",
        ]

        if view.missing_count > 0:
            lines.append(f"[dim]missing[/dim]    {view.missing_count} unobserved or unprobed signals")
        lines.append("[dim]alternative[/dim] an actor Cortex did not observe could account for this")

        return "\n".join(lines)

    def action_inspect(self) -> None:
        if isinstance(self.view_model, AssessmentViewModel):
            refs = [
                {"kind": "obs", "id": "obs-001", "occurred_at_utc": self.view_model.now_utc, "resolution": "resolved", "details": "CPU metric sample"},
                {"kind": "evt", "id": "evt-002", "occurred_at_utc": self.view_model.now_utc, "resolution": "resolved", "details": "Process spawn event"},
            ]
            self.post_message(self.InspectEvidenceRequested(refs))
