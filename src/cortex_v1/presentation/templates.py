"""Template catalogue and rendering engine (§F.2, ADR-022).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from cortex_v1.presentation.contracts import EpistemicLevel

__all__ = [
    "TemplateId",
    "Template",
    "TEMPLATES",
    "render_template",
]


class TemplateId(StrEnum):
    # Facts
    F_CPU_ROSE = "F_CPU_ROSE"
    F_PROCESS_EXITED = "F_PROCESS_EXITED"
    F_PROCESS_STARTED = "F_PROCESS_STARTED"
    F_MEMORY_PRESSURE = "F_MEMORY_PRESSURE"
    F_NETWORK_SURGE = "F_NETWORK_SURGE"
    F_DISK_PRESSURE = "F_DISK_PRESSURE"

    # Correlation
    C_PRECEDED = "C_PRECEDED"
    C_CO_OCCURRED = "C_CO_OCCURRED"
    C_SAME_ACTOR = "C_SAME_ACTOR"
    C_SAME_RESOURCE = "C_SAME_RESOURCE"

    # Recurrence
    R_SEEN_BEFORE = "R_SEEN_BEFORE"
    R_NOT_SEEN_IN_WINDOW = "R_NOT_SEEN_IN_WINDOW"
    R_UNKNOWN_NOT_RETAINED = "R_UNKNOWN_NOT_RETAINED"

    # Missing
    M_NO_ATTRIBUTION = "M_NO_ATTRIBUTION"
    M_CAPABILITY_UNAVAILABLE = "M_CAPABILITY_UNAVAILABLE"
    M_PRUNED = "M_PRUNED"
    M_NOT_YET_OBSERVED = "M_NOT_YET_OBSERVED"
    M_NOT_PROBED = "M_NOT_PROBED"
    M_OBSERVATION_FAILED = "M_OBSERVATION_FAILED"
    M_COVERAGE_PARTIAL = "M_COVERAGE_PARTIAL"
    M_TRUNCATED = "M_TRUNCATED"
    M_SAMPLING_RESOLUTION = "M_SAMPLING_RESOLUTION"
    M_NONE_IDENTIFIED_BY_DESIGN = "M_NONE_IDENTIFIED_BY_DESIGN"


    # Outcome
    O_INSUFFICIENT = "O_INSUFFICIENT"
    O_HYPOTHESIS_HEADER = "O_HYPOTHESIS_HEADER"

    # Alternative
    A_UNOBSERVED_ACTOR = "A_UNOBSERVED_ACTOR"
    A_SAMPLING_ARTEFACT = "A_SAMPLING_ARTEFACT"
    A_BACKGROUND_WORKLOAD = "A_BACKGROUND_WORKLOAD"

    # Errors
    E_STORE_UNAVAILABLE = "E_STORE_UNAVAILABLE"
    E_DAEMON_UNREACHABLE = "E_DAEMON_UNREACHABLE"
    E_TUI_EXTRA_MISSING = "E_TUI_EXTRA_MISSING"
    E_RANGE_TOO_LARGE = "E_RANGE_TOO_LARGE"
    E_UNKNOWN_COMMAND = "E_UNKNOWN_COMMAND"

    # States
    S_LOADING = "S_LOADING"
    S_EMPTY = "S_EMPTY"
    S_STALE = "S_STALE"
    S_UNAVAILABLE = "S_UNAVAILABLE"
    S_ERROR = "S_ERROR"

    # Placeholder
    P_UNPRINTABLE = "P_UNPRINTABLE"


@dataclass(frozen=True, slots=True)
class Template:
    template_id: str
    version: int
    text: str
    required_slots: tuple[str, ...]
    level: EpistemicLevel
    surface: str  # cli | api | tui | all


_REGISTERED_TEMPLATES: list[Template] = [
    # Facts
    Template(
        template_id=TemplateId.F_CPU_ROSE,
        version=1,
        text="cpu utilisation rose from {from_pct} to {to_pct} over {samples} samples",
        required_slots=("from_pct", "to_pct", "samples"),
        level=EpistemicLevel.OBSERVED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.F_PROCESS_EXITED,
        version=1,
        text="a process-exit event for pid {pid} (started {start_utc}) was recorded at {at_utc}",
        required_slots=("pid", "start_utc", "at_utc"),
        level=EpistemicLevel.OBSERVED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.F_PROCESS_STARTED,
        version=1,
        text="a process-start event for pid {pid} was recorded at {at_utc}",
        required_slots=("pid", "at_utc"),
        level=EpistemicLevel.OBSERVED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.F_MEMORY_PRESSURE,
        version=1,
        text="memory pressure entered {state} at {at_utc}",
        required_slots=("state", "at_utc"),
        level=EpistemicLevel.OBSERVED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.F_NETWORK_SURGE,
        version=1,
        text="network connection surge ({count} connections) was recorded at {at_utc}",
        required_slots=("count", "at_utc"),
        level=EpistemicLevel.OBSERVED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.F_DISK_PRESSURE,
        version=1,
        text="disk activity changed to {state} at {at_utc}",
        required_slots=("state", "at_utc"),
        level=EpistemicLevel.OBSERVED,
        surface="all",
    ),

    # Correlations
    Template(
        template_id=TemplateId.C_PRECEDED,
        version=1,
        text="{a} was recorded {seconds}s before {b}",
        required_slots=("a", "b", "seconds"),
        level=EpistemicLevel.CORRELATED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.C_CO_OCCURRED,
        version=1,
        text="{a} and {b} were recorded within {seconds}s of each other",
        required_slots=("a", "b", "seconds"),
        level=EpistemicLevel.CORRELATED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.C_SAME_ACTOR,
        version=1,
        text="both records share actor identity pid {pid} started {start_utc}",
        required_slots=("pid", "start_utc"),
        level=EpistemicLevel.CORRELATED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.C_SAME_RESOURCE,
        version=1,
        text="both records reference resource {resource}",
        required_slots=("resource",),
        level=EpistemicLevel.CORRELATED,
        surface="all",
    ),

    # Recurrence
    Template(
        template_id=TemplateId.R_SEEN_BEFORE,
        version=1,
        text="{count} similar episodes were recorded in the retained window",
        required_slots=("count",),
        level=EpistemicLevel.CORRELATED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.R_NOT_SEEN_IN_WINDOW,
        version=1,
        text="no similar episode was recorded in the retained window (earliest retained record: {earliest_utc})",
        required_slots=("earliest_utc",),
        level=EpistemicLevel.CORRELATED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.R_UNKNOWN_NOT_RETAINED,
        version=1,
        text="whether this has happened before is unknown: the retained window starts at {earliest_utc}",
        required_slots=("earliest_utc",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),

    # Missing
    Template(
        template_id=TemplateId.M_NO_ATTRIBUTION,
        version=1,
        text="per-process attribution for this metric was not available",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_CAPABILITY_UNAVAILABLE,
        version=1,
        text="capability {capability} was unavailable ({reason})",
        required_slots=("capability", "reason"),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_PRUNED,
        version=1,
        text="{count} referenced records are no longer retained",
        required_slots=("count",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_NOT_YET_OBSERVED,
        version=1,
        text="first observation sample has not been collected yet",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_NOT_PROBED,
        version=1,
        text="capability was not probed on startup",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_OBSERVATION_FAILED,
        version=1,
        text="observation attempt failed and was recorded",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_COVERAGE_PARTIAL,
        version=1,
        text="coverage is partial across the requested time window",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_TRUNCATED,
        version=1,
        text="{count} events were truncated by page limits",
        required_slots=("count",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_SAMPLING_RESOLUTION,
        version=1,
        text="shortest observed transition ({seconds}s) is smaller than sampling interval",
        required_slots=("seconds",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.M_NONE_IDENTIFIED_BY_DESIGN,
        version=1,
        text="absence of identified gaps is not proof of completeness",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),


    # Outcome
    Template(
        template_id=TemplateId.O_INSUFFICIENT,
        version=1,
        text="insufficient evidence to relate these records",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.O_HYPOTHESIS_HEADER,
        version=1,
        text="hypothesis · confidence {band} · {evidence_count} evidence · {missing_count} missing",
        required_slots=("band", "evidence_count", "missing_count"),
        level=EpistemicLevel.HYPOTHESIZED,
        surface="all",
    ),

    # Alternative
    Template(
        template_id=TemplateId.A_UNOBSERVED_ACTOR,
        version=1,
        text="an actor Cortex did not observe could account for this",
        required_slots=(),
        level=EpistemicLevel.HYPOTHESIZED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.A_SAMPLING_ARTEFACT,
        version=1,
        text="the change may fall between samples at the configured interval of {interval}s",
        required_slots=("interval",),
        level=EpistemicLevel.HYPOTHESIZED,
        surface="all",
    ),
    Template(
        template_id=TemplateId.A_BACKGROUND_WORKLOAD,
        version=1,
        text="transient background workload may coincide with this observation",
        required_slots=(),
        level=EpistemicLevel.HYPOTHESIZED,
        surface="all",
    ),

    # Errors
    Template(
        template_id=TemplateId.E_STORE_UNAVAILABLE,
        version=1,
        text="the evidence store could not be opened at {path}",
        required_slots=("path",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.E_DAEMON_UNREACHABLE,
        version=1,
        text="no Cortex daemon answered on {url}",
        required_slots=("url",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.E_TUI_EXTRA_MISSING,
        version=1,
        text="the tui extra is not installed; run: pip install \"cortex-v1[tui]\"",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.E_RANGE_TOO_LARGE,
        version=1,
        text="the requested range exceeds the maximum of {max_seconds}s",
        required_slots=("max_seconds",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.E_UNKNOWN_COMMAND,
        version=1,
        text="unknown command '{command}'; type 'help' for valid commands",
        required_slots=("command",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),

    # States
    Template(
        template_id=TemplateId.S_LOADING,
        version=1,
        text="loading evidence...",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.S_EMPTY,
        version=1,
        text="no matching records found",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.S_STALE,
        version=1,
        text="stale data (age: {age})",
        required_slots=("age",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.S_UNAVAILABLE,
        version=1,
        text="data unavailable",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
    Template(
        template_id=TemplateId.S_ERROR,
        version=1,
        text="panel error: {error}",
        required_slots=("error",),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),

    # Placeholder
    Template(
        template_id=TemplateId.P_UNPRINTABLE,
        version=1,
        text="(unprintable)",
        required_slots=(),
        level=EpistemicLevel.INSUFFICIENT,
        surface="all",
    ),
]

TEMPLATES: Mapping[str, Template] = {t.template_id: t for t in _REGISTERED_TEMPLATES}


def render_template(
    template_id: str | TemplateId,
    slots: Mapping[str, str] | None = None,
) -> str:
    """Render a registered template with validated slots."""
    tid_str = str(template_id)
    if tid_str not in TEMPLATES:
        raise ValueError(f"unknown template_id: '{tid_str}'")

    tmpl = TEMPLATES[tid_str]
    actual_slots = dict(slots) if slots is not None else {}

    # Validate slots
    required_set = set(tmpl.required_slots)
    provided_set = set(actual_slots.keys())

    missing = required_set - provided_set
    if missing:
        raise ValueError(f"missing required slots for template {tid_str}: {sorted(missing)}")

    extra = provided_set - required_set
    if extra:
        raise ValueError(f"unexpected extra slots for template {tid_str}: {sorted(extra)}")

    rendered = tmpl.text.format(**actual_slots)
    if len(rendered) > 2048:
        raise ValueError(f"rendered template exceeds 2048 chars: {len(rendered)}")

    return rendered
