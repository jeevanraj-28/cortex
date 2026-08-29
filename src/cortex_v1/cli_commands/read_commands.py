"""Phase 4 CLI read commands: ``capabilities``, ``observers``, ``timeline``, ``episode``, ``self``.

Additive to the existing CLI (extension point 2 — must not mutate doctor/status).
Every command supports ``--json``; human mode prints the §F.7.3 banner first.
Bounds are enforced in the command layer. Exit codes per §F.7.2.
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

import click

from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.presentation.cli_render import render_retained_window_banner, sanitize_for_display
from cortex_v1.presentation.sanitize import sanitize_display

__all__ = [
    "capabilities_cmd",
    "observers_cmd",
    "timeline_cmd",
    "episode_cmd",
    "self_cmd",
]

# §F.7.2 Exit codes
_EXIT_USAGE = 2
_EXIT_STORE_UNAVAILABLE = 3
_EXIT_DEGRADED = 5
_EXIT_TRUNCATED = 6

# §F.7.1 Bounds (from ApiConfig defaults; enforced in CLI layer)
_MAX_LIMIT = 500
_DEFAULT_LIMIT = 50
_DEFAULT_RANGE_SECONDS = 900  # 15 minutes
_MAX_RANGE_SECONDS = 86400  # 24 hours

# Duration string pattern for --last flag
_DURATION_RE = re.compile(r"^(\d+)\s*(s|m|h|d)$", re.IGNORECASE)


def _parse_duration(text: str) -> timedelta | None:
    """Parse a duration string like '15m', '1h', '30s', '2d' into timedelta."""
    m = _DURATION_RE.match(text.strip())
    if not m:
        return None
    value = int(m.group(1))
    unit = m.group(2).lower()
    if unit == "s":
        return timedelta(seconds=value)
    elif unit == "m":
        return timedelta(minutes=value)
    elif unit == "h":
        return timedelta(hours=value)
    elif unit == "d":
        return timedelta(days=value)
    return None


def _parse_iso(iso_str: str) -> datetime | None:
    """Parse an ISO 8601 timestamp to a timezone-aware UTC datetime."""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt
    except Exception:
        return None


def _storage_state_label(app: Any) -> str:
    """Return 'OK' or 'DEGRADED (reason)' string for the banner."""
    try:
        stats = app.storage_engine.stats()
        state = stats.get("state", None)
        if state is None:
            return "OK"
        state_val = state.value if hasattr(state, "value") else str(state)
        if "DEGRADED" in state_val.upper():
            return f"DEGRADED ({state_val})"
        return "OK"
    except Exception:
        return "UNAVAILABLE"


def _earliest_latest(app: Any) -> tuple[datetime | None, datetime | None]:
    """Retrieve earliest and latest retained timestamps from storage engine."""
    try:
        db_path = app.storage_engine._config.database_path
        if not db_path.exists():
            return None, None
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        row = conn.execute(
            "SELECT MIN(occurred_at_utc), MAX(occurred_at_utc) FROM events;"
        ).fetchone()
        conn.close()
        if not row or row[0] is None:
            return None, None
        def parse(s: str) -> datetime:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        return parse(row[0]), parse(row[1])
    except Exception:
        return None, None


def _print_banner(
    app: Any,
    *,
    requested_from_utc: datetime | None = None,
    requested_to_utc: datetime | None = None,
    clamped: bool = False,
) -> None:
    """Print the §F.7.3 retained-window header first in human mode."""
    earliest, latest = _earliest_latest(app)
    store_state = _storage_state_label(app)
    banner = render_retained_window_banner(
        earliest_utc=earliest,
        latest_utc=latest,
        store_state=store_state,
        requested_from_utc=requested_from_utc,
        requested_to_utc=requested_to_utc,
        clamped=clamped,
    )
    click.echo(banner)


def _coverage_to_dict(coverage: Any) -> dict[str, Any]:
    """Convert a RetentionCoverage into the §F.10.1 coverage envelope dict."""
    return {
        "earliest_retained_utc": (
            coverage.earliest_retained_utc.isoformat()
            if coverage.earliest_retained_utc
            else None
        ),
        "latest_retained_utc": (
            coverage.latest_retained_utc.isoformat()
            if coverage.latest_retained_utc
            else None
        ),
        "requested_from_utc": coverage.requested_from_utc.isoformat(),
        "requested_to_utc": coverage.requested_to_utc.isoformat(),
        "fully_covered": coverage.fully_covered,
        "uncovered_reason": coverage.uncovered_reason,
    }


def register_read_commands(cli_group: click.Group) -> None:
    """Register all P4.5 read commands onto an existing Click group."""
    cli_group.add_command(capabilities_cmd)
    cli_group.add_command(observers_cmd)
    cli_group.add_command(timeline_cmd)
    cli_group.add_command(episode_cmd)
    cli_group.add_command(self_cmd)


# --------------------------------------------------------------------------- #
# cortex capabilities                                                          #
# --------------------------------------------------------------------------- #

@click.command("capabilities")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def capabilities_cmd(ctx: click.Context, as_json: bool) -> None:
    """Show system capability status, elevation requirements, and last probe time."""
    app = ctx.obj.get("app")
    if app is None:
        click.echo("E_STORE_UNAVAILABLE: Could not bootstrap Cortex app.", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    try:
        probe_results = app.probe.cached_results or app.probe.probe_all()
    except Exception as exc:
        click.echo(f"E_STORE_UNAVAILABLE: {sanitize_display(str(exc))}", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    store_state = _storage_state_label(app)
    is_degraded = "DEGRADED" in store_state.upper()

    caps_payload: list[dict[str, Any]] = [
        {
            "capability": cap.value,
            "status": res.status.value,
            "mechanism": sanitize_for_display(res.mechanism) if res.mechanism else None,
            "requires_elevation": res.requires_elevation,
            "has_elevation": res.has_elevation,
            "reason": sanitize_for_display(res.reason) if res.reason else None,
            "is_supported": res.is_supported,
            "last_probe_utc": None,  # Phase 3 probe does not expose timestamp; always None
        }
        for cap, res in sorted(probe_results.items(), key=lambda x: x[0].value)
    ]

    if as_json:
        payload: dict[str, Any] = {
            "store_state": store_state,
            "capabilities": caps_payload,
        }
        if is_degraded:
            payload["warnings"] = [f"store: {store_state}"]
        click.echo(canonical_json(payload))
        if is_degraded:
            sys.exit(_EXIT_DEGRADED)
        return

    _print_banner(app)
    click.echo("")
    click.echo("Capabilities:")
    for cap in caps_payload:
        status_label = f"[{cap['status'].upper()}]"
        elev = "elevated" if cap["has_elevation"] else "standard"
        if cap["requires_elevation"] and not cap["has_elevation"]:
            elev += " (elevation required)"
        click.echo(f"  {status_label:<14} {cap['capability']}")
        click.echo(f"    mechanism:  {cap['mechanism'] or 'none'}")
        click.echo(f"    privilege:  {elev}")
        if cap["reason"]:
            click.echo(f"    reason:     {cap['reason']}")

    if is_degraded:
        click.echo(f"\nstore: {store_state}", err=True)
        sys.exit(_EXIT_DEGRADED)


# --------------------------------------------------------------------------- #
# cortex observers                                                             #
# --------------------------------------------------------------------------- #

@click.command("observers")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def observers_cmd(ctx: click.Context, as_json: bool) -> None:
    """Show observer mechanism, health, last error category, and next retry."""
    app = ctx.obj.get("app")
    if app is None:
        click.echo("E_STORE_UNAVAILABLE: Could not bootstrap Cortex app.", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    store_state = _storage_state_label(app)
    is_degraded = "DEGRADED" in store_state.upper()
    scheduler = app.scheduler

    observers_payload: list[dict[str, Any]] = []
    for name, obs in sorted(scheduler.observers.items()):
        health = scheduler.health(name)
        entry: dict[str, Any] = {
            "name": sanitize_for_display(name),
            "version": obs.version,
            "mechanism": sanitize_for_display(getattr(obs, "_mechanism", "unknown")),
            "last_status": None,
            "consecutive_failures": 0,
            "last_error_code": None,
            "last_observed_utc": None,
            "current_interval_seconds": None,
            "is_backing_off": False,
            "next_retry_utc": None,
        }
        if health is not None:
            entry["last_status"] = health.last_status.value if health.last_status else "never_run"
            entry["consecutive_failures"] = health.consecutive_failures
            entry["last_error_code"] = health.last_error_code or None
            entry["last_observed_utc"] = health.last_observed_utc or None
            entry["current_interval_seconds"] = health.current_interval_seconds
            entry["is_backing_off"] = health.is_backing_off
        observers_payload.append(entry)

    if as_json:
        payload: dict[str, Any] = {
            "store_state": store_state,
            "observer_count": len(observers_payload),
            "observers": observers_payload,
        }
        if is_degraded:
            payload["warnings"] = [f"store: {store_state}"]
        click.echo(canonical_json(payload))
        if is_degraded:
            sys.exit(_EXIT_DEGRADED)
        return

    _print_banner(app)
    click.echo("")
    click.echo(f"Observers ({len(observers_payload)}):")
    for obs in observers_payload:
        backing_off_str = " [BACKING OFF]" if obs["is_backing_off"] else ""
        click.echo(f"  {obs['name']} v{obs['version']} [{obs['mechanism']}]{backing_off_str}")
        click.echo(f"    last_status:          {obs['last_status'] or 'never_run'}")
        click.echo(f"    consecutive_failures: {obs['consecutive_failures']}")
        click.echo(f"    last_error_code:      {obs['last_error_code'] or 'none'}")
        click.echo(f"    last_observed_utc:    {obs['last_observed_utc'] or 'never'}")
        click.echo(f"    interval_seconds:     {obs['current_interval_seconds'] or 'unknown'}")

    if is_degraded:
        click.echo(f"\nstore: {store_state}", err=True)
        sys.exit(_EXIT_DEGRADED)


# --------------------------------------------------------------------------- #
# cortex timeline                                                              #
# --------------------------------------------------------------------------- #

@click.command("timeline")
@click.option("--from", "from_iso", default=None, help="ISO start timestamp.")
@click.option("--to", "to_iso", default=None, help="ISO end timestamp.")
@click.option("--last", "last_duration", default=None, help="Duration shorthand, e.g. '15m', '1h', '2d'.")
@click.option("--types", "type_filter", default=None, help="Comma-separated event type filter.")
@click.option("--limit", type=int, default=_DEFAULT_LIMIT, help=f"Maximum items per page (max {_MAX_LIMIT}).")
@click.option("--cursor", default=None, help="Keyset pagination cursor.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def timeline_cmd(
    ctx: click.Context,
    from_iso: str | None,
    to_iso: str | None,
    last_duration: str | None,
    type_filter: str | None,
    limit: int,
    cursor: str | None,
    as_json: bool,
) -> None:
    """Query chronological timeline with keyset pagination and retention coverage."""
    app = ctx.obj.get("app")
    if app is None:
        click.echo("E_STORE_UNAVAILABLE: Could not bootstrap Cortex app.", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    # -- Bounds enforcement: limit ≤ 500 --
    if limit < 1 or limit > _MAX_LIMIT:
        click.echo(
            f"Error: --limit must be between 1 and {_MAX_LIMIT}, got {limit}",
            err=True,
        )
        sys.exit(_EXIT_USAGE)

    # -- Resolve time range --
    now_utc = datetime.now(tz=UTC)

    if last_duration is not None:
        if from_iso or to_iso:
            click.echo("Error: --last cannot be combined with --from/--to", err=True)
            sys.exit(_EXIT_USAGE)
        delta = _parse_duration(last_duration)
        if delta is None:
            click.echo(
                f"Error: invalid duration '{last_duration}'. Use e.g. '15m', '1h', '2d'.",
                err=True,
            )
            sys.exit(_EXIT_USAGE)
        from_dt = now_utc - delta
        to_dt = now_utc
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
    else:
        # Default: last 15 minutes
        from_dt = now_utc - timedelta(seconds=_DEFAULT_RANGE_SECONDS)
        to_dt = now_utc

    # -- Bounds enforcement: range ≤ max_range_seconds --
    range_seconds = (to_dt - from_dt).total_seconds()
    if range_seconds > _MAX_RANGE_SECONDS:
        click.echo(
            f"Error: requested range ({int(range_seconds)}s) exceeds "
            f"maximum of {_MAX_RANGE_SECONDS}s",
            err=True,
        )
        sys.exit(_EXIT_USAGE)

    if range_seconds < 0:
        click.echo("Error: --to must be after --from", err=True)
        sys.exit(_EXIT_USAGE)

    # -- Parse event type filter --
    event_type: str | None = None
    if type_filter:
        # Pass the first type as the filter (timeline API accepts a single type)
        event_type = type_filter.split(",")[0].strip()

    # -- Query --
    try:
        db_path = app.storage_engine._config.database_path
        if not db_path.exists():
            click.echo("E_STORE_UNAVAILABLE: evidence store not found", err=True)
            sys.exit(_EXIT_STORE_UNAVAILABLE)

        page = app.timeline_engine.what_happened(
            from_utc=from_dt,
            to_utc=to_dt,
            event_type=event_type,
            limit=limit,
            cursor=cursor,
        )
    except Exception as exc:
        click.echo(f"E_STORE_UNAVAILABLE: {sanitize_display(str(exc))}", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    store_state = _storage_state_label(app)
    is_degraded = "DEGRADED" in store_state.upper()

    if as_json:
        payload: dict[str, Any] = {
            "api_version": "1",
            "generated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "coverage": _coverage_to_dict(page.coverage),
            "data": {
                "items": [
                    {
                        "item_id": it.item_id,
                        "item_kind": it.item_kind,
                        "occurred_at_utc": it.occurred_at_utc.isoformat(),
                        "event_type": it.event_type,
                        "summary": sanitize_for_display(it.summary) if it.summary else None,
                        "actor_identity": (
                            sanitize_for_display(it.actor_identity) if it.actor_identity else None
                        ),
                        "actor_display_name": (
                            sanitize_for_display(it.actor_display_name) if it.actor_display_name else None
                        ),
                        "episode_id": it.episode_id,
                    }
                    for it in page.items
                ],
            },
            "next_cursor": page.next_cursor,
            "warnings": [],
        }
        if is_degraded:
            payload["warnings"].append({"code": "storage_degraded", "message": store_state})
        click.echo(canonical_json(payload))
        if is_degraded:
            sys.exit(_EXIT_DEGRADED)
        return

    # -- Human mode --
    _print_banner(app, requested_from_utc=from_dt, requested_to_utc=to_dt)
    click.echo("")

    if not page.coverage.fully_covered and page.coverage.uncovered_reason:
        click.echo(f"PARTIAL COVERAGE: {page.coverage.uncovered_reason}")
        click.echo("")

    click.echo(f"Timeline ({len(page.items)} item(s)):")
    for it in page.items:
        actor_str = ""
        display_name = it.actor_display_name or it.actor_identity
        if display_name:
            actor_str = f" [{sanitize_for_display(display_name)}]"
        summary = sanitize_for_display(it.summary) if it.summary else ""
        click.echo(
            f"  [{it.occurred_at_utc.isoformat()}] "
            f"[{it.item_kind.upper():<9}] "
            f"{summary}{actor_str}"
        )

    if page.next_cursor:
        click.echo(f"\nNext page cursor: {page.next_cursor}")

    if is_degraded:
        click.echo(f"\nstore: {store_state}", err=True)
        sys.exit(_EXIT_DEGRADED)


# --------------------------------------------------------------------------- #
# cortex episode <id>                                                          #
# --------------------------------------------------------------------------- #

@click.command("episode")
@click.argument("episode_id")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def episode_cmd(ctx: click.Context, episode_id: str, as_json: bool) -> None:
    """Display comprehensive details for a specific episode."""
    app = ctx.obj.get("app")
    if app is None:
        click.echo("E_STORE_UNAVAILABLE: Could not bootstrap Cortex app.", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    db_path = app.storage_engine._config.database_path
    if not db_path.exists():
        click.echo("E_STORE_UNAVAILABLE: evidence store not found", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        row = conn.execute(
            "SELECT episode_id, state, opened_at_utc, closed_at_utc, "
            "completeness, close_reason, summary, "
            "observed_effects_json, missing_evidence_json, "
            "contrary_evidence_json, merged_into_episode_id, "
            "event_count, detection_count "
            "FROM episodes WHERE episode_id = ?;",
            (episode_id,),
        ).fetchone()

        if not row:
            conn.close()
            click.echo(
                f"Episode '{sanitize_display(episode_id)}' not found.",
                err=True,
            )
            sys.exit(_EXIT_STORE_UNAVAILABLE)

        actor_rows = conn.execute(
            "SELECT actor_kind, actor_identity, actor_display_name "
            "FROM episode_actors WHERE episode_id = ?;",
            (episode_id,),
        ).fetchall()

        event_rows = conn.execute(
            "SELECT event_id FROM events "
            "WHERE episode_id = ? ORDER BY occurred_at_utc ASC;",
            (episode_id,),
        ).fetchall()

        det_rows = conn.execute(
            "SELECT detection_id FROM detections "
            "WHERE episode_id = ? ORDER BY detected_at_utc ASC;",
            (episode_id,),
        ).fetchall()
        conn.close()
    except Exception as exc:
        click.echo(f"E_STORE_UNAVAILABLE: {sanitize_display(str(exc))}", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    actors = [
        {
            "kind": sanitize_for_display(r[0]) if r[0] else None,
            "identity": sanitize_for_display(r[1]) if r[1] else None,
            "display_name": sanitize_for_display(r[2]) if r[2] else None,
        }
        for r in actor_rows
    ]
    event_ids = [r[0] for r in event_rows]
    detection_ids = [r[0] for r in det_rows]

    ep_data: dict[str, Any] = {
        "episode_id": row[0],
        "state": row[1],
        "opened_at_utc": row[2],
        "closed_at_utc": row[3],
        "completeness": row[4],
        "close_reason": row[5],
        "summary": sanitize_for_display(row[6]) if row[6] else None,
        "observed_effects": json.loads(row[7] or "[]"),
        "missing_evidence": json.loads(row[8] or "[]"),
        "contrary_evidence": json.loads(row[9] or "[]"),
        "merged_into_id": row[10],
        "event_count": row[11],
        "detection_count": row[12],
        "actors": actors,
        "event_ids": event_ids,
        "detection_ids": detection_ids,
    }

    store_state = _storage_state_label(app)
    is_degraded = "DEGRADED" in store_state.upper()

    if as_json:
        payload: dict[str, Any] = {
            "api_version": "1",
            "generated_at_utc": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data": ep_data,
            "warnings": [],
        }
        if is_degraded:
            payload["warnings"].append({"code": "storage_degraded", "message": store_state})
        click.echo(canonical_json(payload))
        if is_degraded:
            sys.exit(_EXIT_DEGRADED)
        return

    # -- Human mode --
    _print_banner(app)
    click.echo("")
    click.echo(f"Episode: {ep_data['episode_id']}")
    click.echo("")
    click.echo(f"State:            {ep_data['state']}")
    click.echo(f"Opened At:        {ep_data['opened_at_utc']}")
    click.echo(f"Closed At:        {ep_data['closed_at_utc'] or 'open'}")
    click.echo(f"Completeness:     {ep_data['completeness']}")
    if ep_data["summary"]:
        click.echo(f"Summary:          {ep_data['summary']}")
    click.echo("")
    click.echo("Actors:")
    if actors:
        for a in actors:
            identity = a["identity"] or "unknown"
            display = a["display_name"] or identity
            click.echo(f"  - {display} ({identity})")
    else:
        click.echo("  (none)")
    click.echo(f"\nEvents ({len(event_ids)}): {', '.join(event_ids[:10])}")
    if len(event_ids) > 10:
        click.echo(f"  +{len(event_ids) - 10} more")
    click.echo(f"Detections ({len(detection_ids)}): {', '.join(detection_ids)}")
    if ep_data["missing_evidence"]:
        click.echo(f"Missing Evidence: {', '.join(str(e) for e in ep_data['missing_evidence'])}")
    if ep_data["contrary_evidence"]:
        click.echo(f"Contrary Evidence: {', '.join(str(e) for e in ep_data['contrary_evidence'])}")

    if is_degraded:
        click.echo(f"\nstore: {store_state}", err=True)
        sys.exit(_EXIT_DEGRADED)


# --------------------------------------------------------------------------- #
# cortex self                                                                  #
# --------------------------------------------------------------------------- #

@click.command("self")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def self_cmd(ctx: click.Context, as_json: bool) -> None:
    """Show Cortex self-monitoring health metrics from Phase 3."""
    app = ctx.obj.get("app")
    if app is None:
        click.echo("E_STORE_UNAVAILABLE: Could not bootstrap Cortex app.", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    store_state = _storage_state_label(app)
    is_degraded = "DEGRADED" in store_state.upper()

    try:
        selfmon = app.selfmon_collector
        metrics = selfmon.latest_snapshot() if hasattr(selfmon, "latest_snapshot") else {}
    except Exception:
        metrics = {}

    now_utc = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    if as_json:
        payload: dict[str, Any] = {
            "store_state": store_state,
            "snapshot_utc": now_utc,
            "metrics": {k: (v.value if hasattr(v, "value") else v) for k, v in metrics.items()},
        }
        if is_degraded:
            payload["warnings"] = [f"store: {store_state}"]
        click.echo(canonical_json(payload))
        if is_degraded:
            sys.exit(_EXIT_DEGRADED)
        return

    _print_banner(app)
    click.echo("")
    click.echo(f"Self-monitoring snapshot [{now_utc}]:")
    if not metrics:
        click.echo("  (no metrics available)")
    else:
        for k, v in sorted(metrics.items()):
            val = v.value if hasattr(v, "value") else v
            click.echo(f"  {sanitize_for_display(str(k)):<40} {val}")

    if is_degraded:
        click.echo(f"\nstore: {store_state}", err=True)
        sys.exit(_EXIT_DEGRADED)
