"""Cortex Terminal User Interface (TUI) package (§F.11, §F.12, §F.13, §F.14, §F.15).
"""
from __future__ import annotations

from cortex_v1.tui.app import CortexApp
from cortex_v1.tui.palette_grammar import CommandType, ParsedCommand, parse_palette_command
from cortex_v1.tui.sparkline import render_sparkline
from cortex_v1.tui.viewmodels import PanelState
from cortex_v1.tui.widgets.assessment import AssessmentPanel
from cortex_v1.tui.widgets.base_panel import BasePanel
from cortex_v1.tui.widgets.command_prompt import CommandPrompt
from cortex_v1.tui.widgets.event_stream import EventStreamPanel
from cortex_v1.tui.widgets.evidence_modal import EvidenceModal
from cortex_v1.tui.widgets.header_bar import HeaderBar
from cortex_v1.tui.widgets.insights import InsightsPanel
from cortex_v1.tui.widgets.nav_sidebar import NavSidebar
from cortex_v1.tui.widgets.recent_errors import RecentErrorsPanel
from cortex_v1.tui.widgets.system_information import SystemInformationPanel
from cortex_v1.tui.widgets.system_summary import SystemSummaryPanel
from cortex_v1.tui.widgets.top_processes import TopProcessesPanel

__all__ = [
    "CortexApp",
    "PanelState",
    "BasePanel",
    "HeaderBar",
    "NavSidebar",
    "SystemSummaryPanel",
    "TopProcessesPanel",
    "EventStreamPanel",
    "RecentErrorsPanel",
    "SystemInformationPanel",
    "AssessmentPanel",
    "InsightsPanel",
    "CommandPrompt",
    "EvidenceModal",
    "render_sparkline",
    "parse_palette_command",
    "ParsedCommand",
    "CommandType",
]
