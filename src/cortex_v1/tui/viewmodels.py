"""Pure, frozen view models and builder functions for Cortex TUI (§F.11.3, §F.13).

Strict rules:
- Every view model is a frozen dataclass with no defaults.
- Zero database handles, zero clocks, zero network access.
- All display quantities, badges, and timestamps are pre-formatted.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from cortex_v1.presentation.sanitize import sanitize_display
from cortex_v1.tui.sparkline import render_sparkline

__all__ = [
    "PanelState",
    "HeaderViewModel",
    "NavViewModel",
    "TerminalTooSmallViewModel",
    "SystemSummaryViewModel",
    "ProcessesViewModel",
    "EventsViewModel",
    "InsightsViewModel",
    "AssessmentViewModel",
    "ErrorsViewModel",
    "SystemInfoViewModel",
    "SelfViewModel",
    "build_header_view",
    "build_nav_view",
    "build_terminal_too_small_view",
    "build_system_summary_view",
    "build_processes_view",
    "build_events_view",
    "build_insights_view",
    "build_assessment_view",
    "build_errors_view",
    "build_system_info_view",
    "build_self_view",
    "build_stale_view",
    "build_error_view",
]


class PanelState(Enum):
    """The 7 permitted panel states per §F.13.1."""
    LOADING = "LOADING"
    READY = "READY"
    PARTIAL = "PARTIAL"
    EMPTY = "EMPTY"
    UNAVAILABLE = "UNAVAILABLE"
    STALE = "STALE"
    ERROR = "ERROR"


def _format_utc(dt: datetime | None) -> str:
    if dt is None:
        return "UNKNOWN"
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- View Models ---


@dataclass(frozen=True, slots=True)
class HeaderViewModel:
    daemon_status: str
    storage_status: str
    retained_window: str
    reasoning_status: str
    now_utc: str


@dataclass(frozen=True, slots=True)
class NavViewModel:
    active_index: int
    items: list[tuple[int, str, bool]]


@dataclass(frozen=True, slots=True)
class TerminalTooSmallViewModel:
    min_width: int
    min_height: int
    actual_width: int
    actual_height: int


@dataclass(frozen=True, slots=True)
class SystemSummaryViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    cpu_text: str
    memory_text: str
    disk_text: str
    network_text: str
    series: list[int]
    cpu_sparkline: str
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


@dataclass(frozen=True, slots=True)
class ProcessesViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    processes: list[dict[str, Any]]
    total_count: int
    visible_count: int
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


@dataclass(frozen=True, slots=True)
class EventsViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    events: list[dict[str, Any]]
    total_count: int
    dropped_count: int
    coalesced_count: int
    next_cursor: str | None
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


@dataclass(frozen=True, slots=True)
class InsightsViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    detections_count: int
    episodes_count: int
    recent_insights: list[str]
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


@dataclass(frozen=True, slots=True)
class AssessmentViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    hypothesis: str
    epistemic_level: str
    confidence_band: str
    evidence_count: int
    missing_count: int
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


@dataclass(frozen=True, slots=True)
class ErrorsViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    errors: list[dict[str, Any]]
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


@dataclass(frozen=True, slots=True)
class SystemInfoViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    capabilities: list[dict[str, Any]]
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


@dataclass(frozen=True, slots=True)
class SelfViewModel:
    panel_state: PanelState
    title: str
    now_utc: str
    age_seconds: float
    uptime_seconds: int
    database_bytes: int
    scheduler_drift_ms: float
    drop_counts: int
    missing_reason: str | None
    error_message: str | None
    searched_range: str | None
    retained_window: str | None


# --- Pure Builder Functions ---


def build_header_view(
    health_data: dict[str, Any] | None,
    now_utc: datetime,
    store_degraded: bool = False,
    retained_window: str = "last 24h",
) -> HeaderViewModel:
    """Pure builder for HeaderBar."""
    daemon_status = "OK" if health_data and health_data.get("status") == "ok" else "DOWN"
    storage_status = "DEGRADED" if store_degraded else "OK"
    return HeaderViewModel(
        daemon_status=daemon_status,
        storage_status=storage_status,
        retained_window=retained_window,
        reasoning_status="OFFLINE (deterministic)",
        now_utc=_format_utc(now_utc),
    )


def build_nav_view(active_index: int = 1) -> NavViewModel:
    """Pure builder for NavSidebar."""
    labels = [
        (1, "Overview"),
        (2, "Timeline"),
        (3, "Episodes"),
        (4, "Processes"),
        (5, "Errors"),
        (6, "System"),
        (7, "Self"),
    ]
    items = [(idx, label, idx == active_index) for idx, label in labels]
    return NavViewModel(active_index=active_index, items=items)


def build_terminal_too_small_view(actual_width: int, actual_height: int) -> TerminalTooSmallViewModel:
    """Pure builder for TerminalTooSmall overlay."""
    return TerminalTooSmallViewModel(
        min_width=100,
        min_height=30,
        actual_width=actual_width,
        actual_height=actual_height,
    )


def build_system_summary_view(
    payload: dict[str, Any] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> SystemSummaryViewModel:
    """Pure builder for SystemSummary."""
    if not payload or state == PanelState.LOADING:
        return SystemSummaryViewModel(
            panel_state=state if payload else PanelState.LOADING,
            title="SYSTEM SUMMARY",
            now_utc=_format_utc(now_utc),
            age_seconds=age_seconds,
            cpu_text="--",
            memory_text="--",
            disk_text="--",
            network_text="--",
            series=[],
            cpu_sparkline="",
            missing_reason=None,
            error_message=None,
            searched_range=None,
            retained_window=None,
        )

    # Check for missing metrics
    cpu_item = payload.get("cpu")
    cpu_val = cpu_item.get("value") if isinstance(cpu_item, dict) else None
    mem_item = payload.get("memory")
    mem_val = mem_item.get("value") if isinstance(mem_item, dict) else None
    disk_item = payload.get("disk")
    disk_val = disk_item.get("value") if isinstance(disk_item, dict) else None
    net_item = payload.get("network")
    net_val = net_item.get("value") if isinstance(net_item, dict) else None

    series_raw = payload.get("series", [])
    series = [s for s in series_raw if isinstance(s, (int, float))] if isinstance(series_raw, list) else []
    sparkline_str = render_sparkline([float(s) for s in series], width=16)

    cpu_text = f"{cpu_val:.1f}%" if cpu_val is not None else "NOT_MEASURED"
    mem_text = f"{mem_val:.1f}%" if mem_val is not None else "NOT_MEASURED"
    disk_text = f"{disk_val:.1f}%" if disk_val is not None else "NOT_MEASURED"
    net_text = f"{net_val:.0f} B/s" if net_val is not None else "NOT_MEASURED"

    missing_reason = "NOT_MEASURED" if (cpu_val is None or mem_val is None) else None

    return SystemSummaryViewModel(
        panel_state=state,
        title="SYSTEM SUMMARY",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        cpu_text=cpu_text,
        memory_text=mem_text,
        disk_text=disk_text,
        network_text=net_text,
        series=[int(s) for s in series],
        cpu_sparkline=sparkline_str,
        missing_reason=missing_reason,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_processes_view(
    payload: dict[str, Any] | list[dict[str, Any]] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> ProcessesViewModel:
    """Pure builder for Top Processes."""
    procs: list[dict[str, Any]] = []
    if isinstance(payload, list):
        procs = payload
    elif isinstance(payload, dict):
        procs = payload.get("processes", [])

    sanitized = [
        {
            "pid": int(p.get("pid", 0)),
            "start_time": str(p.get("created_utc") or p.get("start_time") or "2026-08-28T00:00:00Z"),
            "name": sanitize_display(str(p.get("name", ""))),
            "cpu_percent": float(p.get("cpu_percent", 0.0)),
            "rss_bytes": int(p.get("rss_bytes", 0)),
            "evidence_ref": f"ev-proc-{p.get('pid', 0)}",
        }
        for p in procs
    ]

    return ProcessesViewModel(
        panel_state=state,
        title="TOP PROCESSES",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        processes=sanitized,
        total_count=len(sanitized),
        visible_count=min(len(sanitized), 10),
        missing_reason=None,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_events_view(
    payload: dict[str, Any] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> EventsViewModel:
    """Pure builder for Live Event Stream."""
    items = payload.get("items", []) if payload else []
    next_cursor = payload.get("next_cursor") if payload else None
    dropped = int(payload.get("dropped_count", 0)) if payload else 0
    coalesced = int(payload.get("coalesced_count", 0)) if payload else 0

    sanitized = [
        {
            "event_id": str(e.get("event_id", "")),
            "event_type": str(e.get("event_type", "")),
            "occurred_at_utc": str(e.get("occurred_at_utc", "")),
            "payload": e.get("payload", {}),
            "evidence_ref": f"evt-{e.get('event_id', '')}",
        }
        for e in items
    ]

    return EventsViewModel(
        panel_state=state,
        title="LIVE EVENT STREAM",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        events=sanitized,
        total_count=len(sanitized),
        dropped_count=dropped,
        coalesced_count=coalesced,
        next_cursor=next_cursor,
        missing_reason=None,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_insights_view(
    detections: list[dict[str, Any]] | None,
    episodes: list[dict[str, Any]] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> InsightsViewModel:
    """Pure builder for Cortex Insights."""
    det_list = detections or []
    ep_list = episodes or []
    recent: list[str] = []

    for d in det_list[:3]:
        rule = sanitize_display(str(d.get("rule_id", "detection")))
        recent.append(f"DETECTION: {rule}")
    for ep in ep_list[:2]:
        title = sanitize_display(str(ep.get("title", "episode")))
        recent.append(f"EPISODE: {title}")

    return InsightsViewModel(
        panel_state=state,
        title="CORTEX INSIGHTS",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        detections_count=len(det_list),
        episodes_count=len(ep_list),
        recent_insights=recent,
        missing_reason=None,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_assessment_view(
    explanation_dict: dict[str, Any] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> AssessmentViewModel:
    """Pure builder for Current Assessment (§F.14.2)."""
    if not explanation_dict or state == PanelState.LOADING:
        return AssessmentViewModel(
            panel_state=state,
            title="CURRENT ASSESSMENT",
            now_utc=_format_utc(now_utc),
            age_seconds=age_seconds,
            hypothesis="Deterministic null assessment (no model active)",
            epistemic_level="HYPOTHESIS",
            confidence_band="Low",
            evidence_count=0,
            missing_count=0,
            missing_reason=None,
            error_message=None,
            searched_range=None,
            retained_window=None,
        )

    claims = explanation_dict.get("claims", [])
    hyp = claims[0].get("statement", "Deterministic assessment") if claims else "Deterministic assessment"
    chips = explanation_dict.get("evidence_chips", [])
    missing = explanation_dict.get("missing_evidence", [])

    return AssessmentViewModel(
        panel_state=state,
        title="CURRENT ASSESSMENT",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        hypothesis=sanitize_display(hyp),
        epistemic_level=str(explanation_dict.get("epistemic_level", "HYPOTHESIS")),
        confidence_band=str(explanation_dict.get("confidence_band", "Low")),
        evidence_count=len(chips),
        missing_count=len(missing),
        missing_reason=None,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_errors_view(
    observers_payload: list[dict[str, Any]] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> ErrorsViewModel:
    """Pure builder for Recent Errors."""
    obs = observers_payload or []
    error_list = [o for o in obs if o.get("state") != "HEALTHY" or o.get("consecutive_failures", 0) > 0]

    return ErrorsViewModel(
        panel_state=state,
        title="RECENT ERRORS",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        errors=error_list,
        missing_reason=None,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_system_info_view(
    caps_payload: list[dict[str, Any]] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> SystemInfoViewModel:
    """Pure builder for System Information."""
    caps = caps_payload or []
    return SystemInfoViewModel(
        panel_state=state,
        title="SYSTEM INFORMATION",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        capabilities=caps,
        missing_reason=None,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_self_view(
    self_payload: dict[str, Any] | None,
    now_utc: datetime,
    state: PanelState = PanelState.READY,
    age_seconds: float = 0.0,
) -> SelfViewModel:
    """Pure builder for Self Metrics."""
    metrics = self_payload.get("metrics", {}) if self_payload else {}
    return SelfViewModel(
        panel_state=state,
        title="SELF METRICS",
        now_utc=_format_utc(now_utc),
        age_seconds=age_seconds,
        uptime_seconds=int(metrics.get("uptime_seconds", 0)),
        database_bytes=int(metrics.get("database_bytes", 0)),
        scheduler_drift_ms=float(metrics.get("scheduler_drift_ms", 0.0)),
        drop_counts=int(metrics.get("drop_counts", 0)),
        missing_reason=None,
        error_message=None,
        searched_range=None,
        retained_window=None,
    )


def build_stale_view(view: Any, age_seconds: float) -> Any:
    """Return new view model with STALE panel state and updated age_seconds."""
    if hasattr(view, "panel_state") and hasattr(view, "age_seconds"):
        return replace(view, panel_state=PanelState.STALE, age_seconds=age_seconds)
    return view


def build_error_view(view: Any, error_message: str) -> Any:
    """Return new view model with ERROR panel state and error message."""
    if hasattr(view, "panel_state") and hasattr(view, "error_message"):
        return replace(view, panel_state=PanelState.ERROR, error_message=error_message)
    return view
