"""Unit tests for EvidenceModal drilldown screen (§F.14.4).
"""
from __future__ import annotations

import pytest
from textual.app import App, ComposeResult
from textual.widgets import DataTable

from cortex_v1.tui.widgets.assessment import AssessmentPanel
from cortex_v1.tui.widgets.evidence_modal import EvidenceModal


class ModalTestApp(App[None]):
    """Test app for testing EvidenceModal drilldown."""

    def __init__(self, modal: EvidenceModal) -> None:
        super().__init__()
        self.modal = modal

    def compose(self) -> ComposeResult:
        yield AssessmentPanel()

    def on_mount(self) -> None:
        self.push_screen(self.modal)


@pytest.mark.asyncio
async def test_enter_on_claim_opens_modal_with_all_references() -> None:
    """Opening evidence modal populates all backing references into DataTable in one step."""
    references = [
        {"kind": "obs", "id": "obs-101", "occurred_at_utc": "2026-08-28T04:30:00Z", "resolution": "resolved", "details": "CPU spike sample"},
        {"kind": "evt", "id": "evt-202", "occurred_at_utc": "2026-08-28T04:30:05Z", "resolution": "resolved", "details": "Process spawned"},
        {"kind": "det", "id": "det-303", "occurred_at_utc": "2026-08-28T04:30:10Z", "resolution": "resolved", "details": "Threshold detection"},
    ]
    modal = EvidenceModal(title="EVIDENCE DRILL-DOWN", references=references)
    app = ModalTestApp(modal)

    async with app.run_test() as pilot:
        await pilot.pause()
        table = modal.query_one(DataTable)
        assert table.row_count == 3


@pytest.mark.asyncio
async def test_modal_shows_pruned_reason_for_unresolved_reference() -> None:
    """Modal explicitly displays 'pruned_by_retention' reason for unresolved references (Scenario U4)."""
    references = [
        {
            "kind": "evt",
            "id": "evt-ancient-999",
            "occurred_at_utc": "2026-08-27T01:00:00Z",
            "resolution": "pruned_by_retention",
            "unresolved_reason": "Record fell outside 24h retention window",
        }
    ]
    modal = EvidenceModal(title="EVIDENCE DRILL-DOWN", references=references)
    app = ModalTestApp(modal)

    async with app.run_test() as pilot:
        await pilot.pause()
        table = modal.query_one(DataTable)
        assert table.row_count == 1
        # Check cell values
        row_data = table.get_row_at(0)
        assert "EVT" in row_data[0]
        assert "evt-ancient-999" in row_data[1]
        assert "pruned_by_retention" in row_data[3]
        assert "retention window" in row_data[4]
