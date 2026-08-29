"""Textual Application for Cortex TUI (§F.11, §F.12, §F.13, §F.14, §F.15).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal
from textual.widgets import Static

from cortex_v1.client.api_client import CortexClient
from cortex_v1.tui.palette_grammar import CommandType, ParsedCommand
from cortex_v1.tui.viewmodels import (
    build_assessment_view,
    build_errors_view,
    build_events_view,
    build_header_view,
    build_insights_view,
    build_nav_view,
    build_processes_view,
    build_stale_view,
    build_system_info_view,
    build_system_summary_view,
    build_terminal_too_small_view,
)
from cortex_v1.tui.widgets.assessment import AssessmentPanel
from cortex_v1.tui.widgets.base_panel import BasePanel
from cortex_v1.tui.widgets.command_prompt import CommandPrompt
from cortex_v1.tui.widgets.event_stream import EventStreamPanel
from cortex_v1.tui.widgets.evidence_modal import EvidenceModal
from cortex_v1.tui.widgets.header_bar import HeaderBar
from cortex_v1.tui.widgets.insights import InsightsPanel
from cortex_v1.tui.widgets.nav_sidebar import NavSidebar
from cortex_v1.tui.widgets.recent_errors import RecentErrorsPanel
from cortex_v1.tui.widgets.system_summary import SystemSummaryPanel
from cortex_v1.tui.widgets.top_processes import TopProcessesPanel

__all__ = ["CortexApp"]

_CSS_PATH = Path(__file__).parent / "cortex.tcss"


class CortexApp(App[None]):
    """Main Cortex terminal user interface application."""

    CSS_PATH = _CSS_PATH
    BINDINGS = [
        Binding("q", "quit", "Quit", show=True),
        Binding("question_mark", "help", "Help", show=True, key_display="?"),
        Binding("tab", "focus_next", "Next Panel", show=False),
        Binding("shift+tab", "focus_previous", "Prev Panel", show=False),
        Binding("1", "nav_overview", "Overview", show=False),
        Binding("2", "nav_timeline", "Timeline", show=False),
        Binding("3", "nav_episodes", "Episodes", show=False),
        Binding("4", "nav_processes", "Processes", show=False),
        Binding("5", "nav_errors", "Errors", show=False),
        Binding("6", "nav_system", "System", show=False),
        Binding("7", "nav_self", "Self", show=False),
        Binding("r", "refresh_all", "Refresh", show=True),
        Binding("enter", "inspect_current", "Inspect", show=True),
    ]

    def __init__(self, client: CortexClient | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.client: CortexClient = client or CortexClient()
        self.active_nav_index: int = 1
        self._consecutive_failures: dict[str, int] = {}

        # Widgets
        self.header_bar = HeaderBar()
        self.nav_sidebar = NavSidebar()
        self.p_summary = SystemSummaryPanel()
        self.p_insights = InsightsPanel()
        self.p_events = EventStreamPanel()
        self.p_assessment = AssessmentPanel()
        self.p_processes = TopProcessesPanel()
        self.p_errors_system = RecentErrorsPanel()
        self.command_prompt = CommandPrompt()
        self.too_small_overlay = Static("", id="too-small-container")
        self.too_small_overlay.display = False

    def compose(self) -> ComposeResult:
        yield self.header_bar
        with Horizontal(id="main-layout"):
            yield self.nav_sidebar
            with Container(id="grid-container"):
                yield self.p_summary
                yield self.p_insights
                yield self.p_events
                yield self.p_assessment
                yield self.p_processes
                yield self.p_errors_system
        yield self.command_prompt
        yield self.too_small_overlay

    def on_mount(self) -> None:
        """Mount hook setting up intervals and initial view rendering."""
        now = datetime.now(tz=UTC)
        self.header_bar.update_view(build_header_view(None, now))
        self.nav_sidebar.update_view(build_nav_view(self.active_nav_index))

        # Initial fetch
        self._fetch_all()

        # Cadences per §F.11.4
        self.set_interval(2.0, self._fetch_header_and_summary)
        self.set_interval(3.0, self._fetch_processes)
        self.set_interval(1.0, self._fetch_events)
        self.set_interval(5.0, self._fetch_insights)
        self.set_interval(10.0, self._fetch_assessment)
        self.set_interval(5.0, self._fetch_errors)
        self.set_interval(60.0, self._fetch_system_info)
        self.set_interval(10.0, self._fetch_self)

    def on_resize(self, event: Any) -> None:
        """Enforce minimum 100x30 dimensions per §F.12.1."""
        width = event.size.width
        height = event.size.height
        if width < 100 or height < 30:
            vm = build_terminal_too_small_view(width, height)
            msg = (
                f"[b]TERMINAL TOO SMALL[/b]\n\n"
                f"Minimum size required: {vm.min_width} cols × {vm.min_height} rows\n"
                f"Current terminal size: {vm.actual_width} cols × {vm.actual_height} rows\n\n"
                f"[dim]Please expand terminal window to continue.[/dim]"
            )
            self.too_small_overlay.update(msg)
            self.too_small_overlay.display = True
        else:
            self.too_small_overlay.display = False

    # --- Background Fetch Workers ---

    def _fetch_all(self) -> None:
        self._fetch_header_and_summary()
        self._fetch_processes()
        self._fetch_events()
        self._fetch_insights()
        self._fetch_assessment()
        self._fetch_errors()
        self._fetch_system_info()
        self._fetch_self()

    def _fetch_header_and_summary(self) -> None:
        self.run_worker(self._work_header_and_summary, thread=True, exclusive=True, group="summary")

    def _work_header_and_summary(self) -> None:
        now = datetime.now(tz=UTC)
        try:
            health = self.client.health()
            summary = self.client.system_summary()
            self.header_bar.update_view(build_header_view(health, now))
            self.p_summary.update_view(build_system_summary_view(summary, now))
            self._consecutive_failures["summary"] = 0
        except Exception:
            self._handle_failure("summary", self.p_summary)

    def _fetch_processes(self) -> None:
        self.run_worker(self._work_processes, thread=True, exclusive=True, group="processes")

    def _work_processes(self) -> None:
        now = datetime.now(tz=UTC)
        try:
            procs = self.client.processes_top()
            self.p_processes.update_view(build_processes_view(procs, now))
            self._consecutive_failures["processes"] = 0
        except Exception:
            self._handle_failure("processes", self.p_processes)

    def _fetch_events(self) -> None:
        self.run_worker(self._work_events, thread=True, exclusive=True, group="events")

    def _work_events(self) -> None:
        now = datetime.now(tz=UTC)
        try:
            tl = self.client.timeline()
            self.p_events.update_view(build_events_view(tl, now))
            self._consecutive_failures["events"] = 0
        except Exception:
            self._handle_failure("events", self.p_events)

    def _fetch_insights(self) -> None:
        self.run_worker(self._work_insights, thread=True, exclusive=True, group="insights")

    def _work_insights(self) -> None:
        now = datetime.now(tz=UTC)
        try:
            det = self.client.detections().get("data", {}).get("detections", [])
            eps = self.client.episodes().get("data", {}).get("episodes", [])
            self.p_insights.update_view(build_insights_view(det, eps, now))
            self._consecutive_failures["insights"] = 0
        except Exception:
            self._handle_failure("insights", self.p_insights)

    def _fetch_assessment(self) -> None:
        self.run_worker(self._work_assessment, thread=True, exclusive=True, group="assessment")

    def _work_assessment(self) -> None:
        now = datetime.now(tz=UTC)
        try:
            exp = self.client.explain_range(now - timedelta(minutes=15), now)
            self.p_assessment.update_view(build_assessment_view(exp, now))
            self._consecutive_failures["assessment"] = 0
        except Exception:
            self._handle_failure("assessment", self.p_assessment)

    def _fetch_errors(self) -> None:
        self.run_worker(self._work_errors, thread=True, exclusive=True, group="errors")

    def _work_errors(self) -> None:
        now = datetime.now(tz=UTC)
        try:
            obs = self.client.observers()
            self.p_errors_system.update_view(build_errors_view(obs, now))
            self._consecutive_failures["errors"] = 0
        except Exception:
            self._handle_failure("errors", self.p_errors_system)

    def _fetch_system_info(self) -> None:
        self.run_worker(self._work_system_info, thread=True, exclusive=True, group="system_info")

    def _work_system_info(self) -> None:
        now = datetime.now(tz=UTC)
        try:
            caps = self.client.capabilities()
            self.p_errors_system.update_view(build_system_info_view(caps, now))
            self._consecutive_failures["system_info"] = 0
        except Exception:
            self._handle_failure("system_info", self.p_errors_system)

    def _fetch_self(self) -> None:
        self.run_worker(self._work_self, thread=True, exclusive=True, group="self")

    def _work_self(self) -> None:
        try:
            self.client.self_metrics()
            self._consecutive_failures["self"] = 0
        except Exception:
            pass

    def _handle_failure(self, key: str, panel: BasePanel) -> None:
        count = self._consecutive_failures.get(key, 0) + 1
        self._consecutive_failures[key] = count
        if panel.view_model is not None:
            if count >= 3:
                from cortex_v1.tui.viewmodels import build_error_view
                panel.update_view(build_error_view(panel.view_model, "E_DAEMON_UNREACHABLE"))
            else:
                age = getattr(panel.view_model, "age_seconds", 0.0) + 2.0
                panel.update_view(build_stale_view(panel.view_model, age))

    # --- Actions & Handlers ---

    async def on_assessment_panel_inspect_evidence_requested(self, event: AssessmentPanel.InspectEvidenceRequested) -> None:
        """Handle 1-keystroke drilldown into evidence backing claims (§F.14.4)."""
        await self.push_screen(EvidenceModal(title="CURRENT ASSESSMENT EVIDENCE", references=event.references))

    def on_command_prompt_command_submitted(self, event: CommandPrompt.CommandSubmitted) -> None:
        """Handle submitted command palette instructions strictly per §F.15.2."""
        parsed: ParsedCommand = event.parsed
        if parsed.command_type == CommandType.HELP:
            self.action_help()
        elif parsed.command_type == CommandType.QUIT:
            self.exit()
        elif parsed.command_type == CommandType.REFRESH:
            self.action_refresh_all()
        elif parsed.command_type == CommandType.EXPLAIN:
            self._fetch_assessment()
        elif parsed.command_type == CommandType.TIMELINE:
            self._fetch_events()

    def action_inspect_current(self) -> None:
        """Inspect evidence for focused widget."""
        self.p_assessment.action_inspect()

    def action_nav_overview(self) -> None:
        self._set_nav(1)

    def action_nav_timeline(self) -> None:
        self._set_nav(2)

    def action_nav_episodes(self) -> None:
        self._set_nav(3)

    def action_nav_processes(self) -> None:
        self._set_nav(4)

    def action_nav_errors(self) -> None:
        self._set_nav(5)

    def action_nav_system(self) -> None:
        self._set_nav(6)

    def action_nav_self(self) -> None:
        self._set_nav(7)

    def _set_nav(self, index: int) -> None:
        self.active_nav_index = index
        self.nav_sidebar.update_view(build_nav_view(index))

    def action_refresh_all(self) -> None:
        self._fetch_all()

    def action_help(self) -> None:
        from cortex_v1.tui.palette_grammar import VALID_GRAMMAR_HELP
        self.command_prompt._feedback.update(f"[cyan]{VALID_GRAMMAR_HELP}[/cyan]")
        self.command_prompt._feedback.display = True
