"""Phase 4 CLI ``cortex export`` command (§F.7, §F.8).

Exports evidence bundles with deterministic formatting, optional CSV formula injection
neutralization, salted command-line/path redaction, and SHA-256 integrity manifest.
"""
from __future__ import annotations

import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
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
from cortex_v1.presentation.explanation.engine import NullReasonerEngine
from cortex_v1.presentation.explanation.scope import EpisodeScope, RangeScope
from cortex_v1.presentation.export.bundle import ExportBundleBuilder
from cortex_v1.presentation.export.redaction import Redactor
from cortex_v1.presentation.sanitize import sanitize_display

__all__ = ["export_cmd"]


@click.command("export")
@click.option("--from", "from_iso", default=None, help="ISO start timestamp.")
@click.option("--to", "to_iso", default=None, help="ISO end timestamp.")
@click.option("--last", "last_duration", default=None, help="Duration shorthand, e.g. '15m', '1h', '2d'.")
@click.option("--episode", "episode_id", default=None, help="Episode ID to export.")
@click.option("--out", "out_path", default=None, help="Output directory for the export bundle.")
@click.option(
    "--format",
    "export_format",
    type=click.Choice(["ndjson", "json", "csv"]),
    default="ndjson",
    help="Export format (default: ndjson).",
)
@click.option(
    "--include-command-lines",
    "include_command_lines",
    is_flag=True,
    default=False,
    help="Opt-in to plain unredacted command lines (recorded in manifest).",
)
@click.option("--json", "as_json", is_flag=True, default=False, help="Output manifest in JSON format.")
@click.pass_context
def export_cmd(
    ctx: click.Context,
    from_iso: str | None,
    to_iso: str | None,
    last_duration: str | None,
    episode_id: str | None,
    out_path: str | None,
    export_format: str,
    include_command_lines: bool,
    as_json: bool,
) -> None:
    """Generate a deterministic, redacted evidence export bundle (§F.8)."""
    app = ctx.obj.get("app")
    if app is None:
        click.echo("E_STORE_UNAVAILABLE: Could not bootstrap Cortex app.", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    db_path = app.storage_engine._config.database_path
    if not db_path.exists():
        click.echo("E_STORE_UNAVAILABLE: evidence store not found", err=True)
        sys.exit(_EXIT_STORE_UNAVAILABLE)

    now_utc = datetime.now(tz=UTC)
    from_dt: datetime | None = None
    to_dt: datetime | None = None

    if episode_id is not None:
        if from_iso or to_iso or last_duration:
            click.echo("Error: --episode cannot be combined with --from, --to, or --last", err=True)
            sys.exit(_EXIT_USAGE)
        # Query episode bounds from DB
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            row = conn.execute(
                "SELECT opened_at_utc, closed_at_utc FROM episodes WHERE episode_id = ?;", (episode_id,)
            ).fetchone()
            conn.close()
            if not row:
                click.echo(f"Episode '{sanitize_display(episode_id)}' not found in evidence store.", err=True)
                sys.exit(_EXIT_STORE_UNAVAILABLE)
            from_dt = datetime.fromisoformat(row[0].replace("Z", "+00:00")) - timedelta(seconds=60)
            if row[1]:
                to_dt = datetime.fromisoformat(row[1].replace("Z", "+00:00")) + timedelta(seconds=60)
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
        from_dt = now_utc - timedelta(seconds=900)
        to_dt = now_utc

    # Bounds enforcement
    range_seconds = (to_dt - from_dt).total_seconds()
    if range_seconds > _MAX_RANGE_SECONDS:
        click.echo(f"Error: requested range ({int(range_seconds)}s) exceeds maximum of {_MAX_RANGE_SECONDS}s", err=True)
        sys.exit(_EXIT_USAGE)

    if range_seconds < 0:
        click.echo("Error: --to timestamp cannot precede --from timestamp", err=True)
        sys.exit(_EXIT_USAGE)

    # Determine output directory
    if out_path:
        target_dir = Path(out_path)
    else:
        time_tag = now_utc.strftime("%Y%m%dT%H%M%SZ")
        target_dir = Path(f"cortex-export-{time_tag}")

    # Build explanation if possible
    explanation: Any = None
    try:
        config = ExplanationConfig()
        engine = NullReasonerEngine(config)
        scope = EpisodeScope(episode_id=episode_id) if episode_id else RangeScope(from_utc=from_dt, to_utc=to_dt)
        explanation = engine.explain_candidates(
            scope=scope,
            candidates=[],
            earliest_retained_utc=None,
            latest_retained_utc=None,
            similar_count=0,
            now_utc=now_utc,
        )
    except Exception:
        pass

    redactor = Redactor()
    builder = ExportBundleBuilder(
        db_path=db_path,
        redactor=redactor,
        include_command_lines=include_command_lines,
    )

    manifest = builder.build_bundle(
        out_dir=target_dir,
        from_utc=from_dt,
        to_utc=to_dt,
        now_utc=now_utc,
        explanation=explanation,
        app=app,
        export_format=export_format,
    )

    store_state = _storage_state_label(app)
    is_degraded = "DEGRADED" in store_state.upper()

    if as_json:
        click.echo(canonical_json(manifest.to_dict()))
        if is_degraded:
            sys.exit(_EXIT_DEGRADED)
        return

    _print_banner(app, requested_from_utc=from_dt, requested_to_utc=to_dt)
    click.echo("")
    click.echo(f"Export Bundle Generated: {target_dir.resolve()}")
    click.echo(f"Tool Version:            {manifest.tool_version}")
    click.echo(f"Command-Line Redaction:  {manifest.redaction['command_lines']}")
    click.echo(f"Salt ID:                 {manifest.redaction['salt_id']}")
    click.echo(f"Parts ({len(manifest.parts)}):")
    for p in manifest.parts:
        click.echo(f"  - {p.name:<22} {p.bytes:>8} bytes  ({p.lines:>5} lines)  SHA256: {p.sha256[:16]}…")

    if is_degraded:
        click.echo(f"\nstore: {store_state}", err=True)
        sys.exit(_EXIT_DEGRADED)
