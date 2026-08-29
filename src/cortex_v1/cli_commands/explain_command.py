"""Phase 4 CLI ``cortex explain`` command (§F.7, §F.14, §F.15).

Accepts only fixed grammar:
- ``cortex explain --last <duration>``
- ``cortex explain --from <iso> --to <iso>``
- ``cortex explain --episode <id>``

Free text and natural language inputs are rejected with exit code 2.
Human mode renders the §F.14.2 assessment block; JSON mode outputs canonical JSON.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

import click

from cortex_v1.cli_commands.read_commands import (
    _EXIT_DEGRADED,
    _EXIT_STORE_UNAVAILABLE,
    _EXIT_USAGE,
    _MAX_RANGE_SECONDS,
    _parse_duration,
    _parse_iso,
    _print_banner,
    _storage_state_label,
)
from cortex_v1.core.configuration import ExplanationConfig
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.presentation.contracts import EpistemicLevel, Explanation
from cortex_v1.presentation.explanation.engine import NullReasonerEngine
from cortex_v1.presentation.explanation.facts import RawFactCandidate
from cortex_v1.presentation.explanation.scope import EpisodeScope, RangeScope
from cortex_v1.presentation.sanitize import sanitize_display
from cortex_v1.presentation.templates import render_template

__all__ = ["explain_cmd"]

_EPISODE_PADDING_SECONDS = 60


def _render_assessment_block(explanation: Explanation) -> str:
    """Render the §F.14.2 CURRENT ASSESSMENT block for CLI human mode."""
    lines: list[str] = ["CURRENT ASSESSMENT                                   [enter] inspect evidence"]

    # Header line
    if explanation.outcome_level == EpistemicLevel.INSUFFICIENT:
        corr_count = len(explanation.correlations)
        missing_count = len(explanation.missing_evidence)
        lines.append(f"○ INSUFFICIENT EVIDENCE · {corr_count} correlations · {missing_count} missing")
    else:
        level_name = explanation.outcome_level.name
        glyph = "◇"
        conf_str = explanation.confidence.capitalize()
        ev_count = len(explanation.chips)
        missing_count = len(explanation.missing_evidence)
        cap_str = ""
        if explanation.confidence_caps_applied:
            cap_str = f" · capped: {', '.join(explanation.confidence_caps_applied)}"
        lines.append(f"{glyph} {level_name} · Confidence: {conf_str} · {ev_count} evidence · {missing_count} missing{cap_str}")

    lines.append("")

    # Facts
    for f in explanation.facts:
        rendered = render_template(f.template_id, dict(f.slots))
        lines.append(f"observed   {rendered}")

    # Correlations
    for c in explanation.correlations:
        rendered = render_template(c.template_id, dict(c.slots))
        lines.append(f"correlated {rendered}")

    # Evidence chips
    if explanation.chips:
        chip_strs = [f"[{c.kind[:3]}:{c.reference_id[:8]}…]" for c in explanation.chips[:5]]
        if len(explanation.chips) > 5:
            chip_strs.append(f"+{len(explanation.chips) - 5} more")
        lines.append("")
        lines.append(f"evidence   {' '.join(chip_strs)}")

    # Missing evidence
    if explanation.missing_evidence:
        lines.append("")
        for m_id, reason in explanation.missing_evidence:
            try:
                # Attempt to render known missing template if exists, else format reason
                slots: dict[str, str] = {}
                if m_id == "M_PRUNED":
                    slots = {"count": "1"}
                elif m_id == "M_CAPABILITY_UNAVAILABLE":
                    slots = {"capability": "process_cpu_attribution", "reason": "requires elevation"}
                elif m_id == "M_SAMPLING_RESOLUTION":
                    slots = {"interval": "2"}
                rendered = render_template(m_id, slots)
                lines.append(f"missing    {rendered}")
            except Exception:
                lines.append(f"missing    {reason.value}")

    # Alternatives
    for c in explanation.correlations:
        for alt_id in c.alternatives:
            try:
                rendered = render_template(alt_id, {"interval": "2"})
                lines.append(f"alternative {rendered}")
            except Exception:
                pass

    return "\n".join(lines)


@click.command("explain")
@click.option("--from", "from_iso", default=None, help="ISO start timestamp.")
@click.option("--to", "to_iso", default=None, help="ISO end timestamp.")
@click.option("--last", "last_duration", default=None, help="Duration shorthand, e.g. '15m', '1h', '2d'.")
@click.option("--episode", "episode_id", default=None, help="Episode ID to explain.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.argument("extra_args", nargs=-1, type=click.UNPROCESSED)
@click.pass_context
def explain_cmd(
    ctx: click.Context,
    from_iso: str | None,
    to_iso: str | None,
    last_duration: str | None,
    episode_id: str | None,
    as_json: bool,
    extra_args: tuple[str, ...],
) -> None:
    """Produce a deterministic, evidence-backed assessment of system activity."""
    # 1. Reject free-text / natural language input (§F.15.2)
    if extra_args:
        free_text = " ".join(extra_args)
        click.echo(
            f"Error: cortex explain accepts only fixed grammar (--last, --from/--to, --episode).\n"
            f"Free-text queries like '{sanitize_display(free_text)}' are not supported in Phase 4.",
            err=True,
        )
        sys.exit(_EXIT_USAGE)

    app = ctx.obj.get("app")
    if app is None:
        click.echo("E_STORE_UNAVAILABLE: Could not bootstrap Cortex app.", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    db_path = app.storage_engine._config.database_path
    if not db_path.exists():
        click.echo("E_STORE_UNAVAILABLE: evidence store not found", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    now_utc = datetime.now(tz=UTC)
    scope: Any = None
    from_dt: datetime | None = None
    to_dt: datetime | None = None

    if episode_id is not None:
        if from_iso or to_iso or last_duration:
            click.echo("Error: --episode cannot be combined with --from, --to, or --last", err=True)
            sys.exit(_EXIT_USAGE)
        scope = EpisodeScope(episode_id=episode_id)
        # Find episode start/end in DB
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            row = conn.execute("SELECT opened_at_utc, closed_at_utc FROM episodes WHERE episode_id = ?;", (episode_id,)).fetchone()
            conn.close()
            if not row:
                click.echo(f"Episode '{sanitize_display(episode_id)}' not found in evidence store.", err=True)
                sys.exit(_EXIT_STORE_UNAVAILABLE)
            from_dt = datetime.fromisoformat(row[0].replace("Z", "+00:00")) - timedelta(seconds=_EPISODE_PADDING_SECONDS)
            if row[1]:
                to_dt = datetime.fromisoformat(row[1].replace("Z", "+00:00")) + timedelta(seconds=_EPISODE_PADDING_SECONDS)
            else:
                to_dt = now_utc
        except Exception as exc:
            click.echo(f"E_STORE_UNAVAILABLE: {sanitize_display(str(exc))}", err=True)
            sys.exit(_EXIT_STORE_UNAVAILABLE)

    elif last_duration is not None:
        if from_iso or to_iso:
            click.echo("Error: --last cannot be combined with --from/--to", err=True)
            sys.exit(_EXIT_USAGE)
        delta = _parse_duration(last_duration)
        if delta is None:
            click.echo(f"Error: invalid duration '{last_duration}'. Use e.g. '15m', '1h', '2d'.", err=True)
            sys.exit(_EXIT_USAGE)
        from_dt = now_utc - delta
        to_dt = now_utc
        scope = RangeScope(from_utc=from_dt, to_utc=to_dt)

    elif from_iso and to_iso:
        parsed_from = _parse_iso(from_iso)
        parsed_to = _parse_iso(to_iso)
        if parsed_from is None:
            click.echo(f"Error: invalid --from timestamp: {from_iso}", err=True)
            sys.exit(_EXIT_USAGE)
        if parsed_to is None:
            click.echo(f"Error: invalid --to timestamp: {to_iso}", err=True)
            sys.exit(_EXIT_USAGE)
        from_dt = parsed_from
        to_dt = parsed_to
        scope = RangeScope(from_utc=from_dt, to_utc=to_dt)

    else:
        # Default: last 15 minutes
        from_dt = now_utc - timedelta(seconds=900)
        to_dt = now_utc
        scope = RangeScope(from_utc=from_dt, to_utc=to_dt)

    # Range bound enforcement
    if (to_dt - from_dt).total_seconds() > _MAX_RANGE_SECONDS:
        click.echo(f"Error: requested range exceeds maximum of {_MAX_RANGE_SECONDS}s", err=True)
        sys.exit(_EXIT_USAGE)

    if (to_dt - from_dt).total_seconds() < 0:
        click.echo("Error: --to timestamp cannot precede --from timestamp", err=True)
        sys.exit(_EXIT_USAGE)

    # Read candidates from database
    candidates: list[RawFactCandidate] = []
    earliest_retained_utc: datetime | None = None
    latest_retained_utc: datetime | None = None
    similar_count = 0

    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        row = conn.execute("SELECT MIN(occurred_at_utc), MAX(occurred_at_utc) FROM events;").fetchone()
        if row and row[0]:
            earliest_retained_utc = datetime.fromisoformat(row[0].replace("Z", "+00:00"))
            latest_retained_utc = datetime.fromisoformat(row[1].replace("Z", "+00:00"))

        from_str = from_dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        to_str = to_dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        # Collect event candidates
        evt_rows = conn.execute(
            "SELECT event_id, event_type, occurred_at_utc, actor_identity, payload_json FROM events "
            "WHERE occurred_at_utc >= ? AND occurred_at_utc <= ? "
            "ORDER BY occurred_at_utc ASC, event_id ASC LIMIT 500;",
            (from_str, to_str),
        ).fetchall()

        for r in evt_rows:
            payload = json.loads(r[4]) if r[4] else {}
            evt_id = r[0]
            evt_type = r[1]
            occ_dt = datetime.fromisoformat(r[2].replace("Z", "+00:00"))
            
            slots: tuple[tuple[str, str], ...]
            if "start" in evt_type:
                template_id = "F_PROCESS_STARTED"
                slots = (("pid", str(payload.get("pid", "0"))), ("at_utc", r[2]))
            else:
                template_id = "F_PROCESS_EXITED"
                slots = (("pid", str(payload.get("pid", "0"))), ("start_utc", r[2]), ("at_utc", r[2]))

            candidates.append(
                RawFactCandidate(
                    category=4,
                    occurred_at_utc=occ_dt,
                    item_id=evt_id,
                    template_id=template_id,
                    slots=slots,
                    evidence_refs=(evt_id,),
                    actor_label=r[3],
                    actor_pid=payload.get("pid"),
                    actor_start_time=str(payload.get("create_time_epoch", "")),
                    resource_id=None,
                )
            )

        # Count similar episodes if looking at an episode
        if episode_id:
            ep_row = conn.execute("SELECT count(*) FROM episodes WHERE episode_id != ?;", (episode_id,)).fetchone()
            if ep_row:
                similar_count = ep_row[0]

        conn.close()
    except Exception as exc:
        click.echo(f"E_STORE_UNAVAILABLE: {sanitize_display(str(exc))}", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    # Deterministic NullReasoner execution
    config = ExplanationConfig()
    engine = NullReasonerEngine(config)
    explanation = engine.explain_candidates(
        scope=scope,
        candidates=candidates,
        earliest_retained_utc=earliest_retained_utc,
        latest_retained_utc=latest_retained_utc,
        similar_count=similar_count,
        now_utc=now_utc,
    )

    store_state = _storage_state_label(app)
    is_degraded = "DEGRADED" in store_state.upper()

    if as_json:
        payload_dict = json.loads(canonical_json(explanation))
        click.echo(canonical_json(payload_dict))
        if is_degraded:
            sys.exit(_EXIT_DEGRADED)
        return

    # Human mode
    _print_banner(app, requested_from_utc=from_dt, requested_to_utc=to_dt, clamped=explanation.coverage.clamped)
    click.echo("")
    click.echo(_render_assessment_block(explanation))

    if is_degraded:
        click.echo(f"\nstore: {store_state}", err=True)
        sys.exit(_EXIT_DEGRADED)
