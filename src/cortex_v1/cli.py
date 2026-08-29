"""Cortex Operator CLI.

Provides operator commands for observing, querying, replaying,
and maintaining the Cortex event, detection, and episode database.
All commands support `--json`.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click

from cortex_v1.cli_commands import (
    explain_cmd,
    export_cmd,
    model_cmd,
    reason_cmd,
    recommendations_cmd,
    register_read_commands,
    tui_command,
)
from cortex_v1.cli_commands.actions import action_cli
from cortex_v1.core.bootstrap import create_app
from cortex_v1.core.configuration import RetentionConfig
from cortex_v1.core.contracts import CapabilityStatus
from cortex_v1.core.detection.contracts import Severity
from cortex_v1.core.events.envelope import EventLane
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.plugins import UnauthorizedPluginError
from cortex_v1.core.storage.retention import RetentionPruner
from cortex_v1.core.timeline.contracts import RetentionCoverage
from cortex_v1.core.timeline.replay import StoredEvidenceReplayEngine
from cortex_v1.core.timeline.replay_contracts import ReplayRequest, SchemaDriftError


def _render_honesty_banner(coverage: RetentionCoverage | None) -> None:
    """Print human-mode honesty banner describing retention coverage window."""
    if coverage is None:
        return

    earliest_str = coverage.earliest_retained_utc.isoformat() if coverage.earliest_retained_utc else "none"
    latest_str = coverage.latest_retained_utc.isoformat() if coverage.latest_retained_utc else "none"
    click.echo(
        f"Retained window: {earliest_str} to {latest_str}. "
        "Records outside this window were removed by retention, not absent from the system."
    )
    if not coverage.fully_covered and coverage.uncovered_reason:
        click.echo(f"PARTIAL COVERAGE: {coverage.uncovered_reason}")


def _parse_iso(iso_str: str | None) -> datetime | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt
    except Exception:
        raise click.BadParameter(f"Invalid ISO timestamp: {iso_str}")


@click.group()
@click.version_option(version="1.0.0", message="Cortex v1.0")
@click.pass_context
def cli(ctx: click.Context) -> None:
    """Cortex v1.0 - Local-first, event-driven intelligence layer.

    Cortex observes system state and creates understanding from raw metrics.
    It never modifies the operating system - only observes.
    """
    ctx.ensure_object(dict)
    if "app" not in ctx.obj:
        try:
            ctx.obj["app"] = create_app()
        except Exception as e:
            click.echo(f"Error bootstrapping Cortex: {e}", err=True)
            sys.exit(1)


@cli.command("run")
@click.option("--duration", type=int, default=None, help="Duration in seconds to run the daemon.")
@click.pass_context
def run_cmd(ctx: click.Context, duration: int | None) -> None:
    """Run the Cortex live daemon continuously or for a fixed duration."""
    app = ctx.obj["app"]
    app.start()
    click.echo(f"Cortex daemon started. Database: {app.storage_engine._config.database_path}")
    try:
        if duration is not None:
            time.sleep(duration)
        else:
            while True:
                time.sleep(1.0)
    except KeyboardInterrupt:
        click.echo("\nInterrupt received, stopping Cortex...")
    finally:
        app.stop()
        click.echo("Cortex daemon cleanly stopped.")


@cli.command("doctor")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output diagnostics in JSON format.")
@click.pass_context
def doctor_cmd(ctx: click.Context, as_json: bool) -> None:
    """Check host system capabilities, permissions, and diagnostic health."""
    app = ctx.obj["app"]
    probe_results = app.probe.cached_results
    if not probe_results:
        probe_results = app.probe.probe_all()

    has_failure = any(r.status == CapabilityStatus.FAILED for r in probe_results.values())

    if as_json:
        doc_data: dict[str, Any] = {
            "environment": app.config.environment,
            "adapter": type(app.system_adapter).__name__,
            "capabilities": {
                cap.value: {
                    "status": res.status.value,
                    "mechanism": res.mechanism if res.mechanism else "unavailable (no probe mechanism)",
                    "requires_elevation": res.requires_elevation,
                    "has_elevation": res.has_elevation,
                    "reason": res.reason,
                    "is_supported": res.is_supported,
                    "should_schedule": res.should_schedule,
                }
                for cap, res in sorted(probe_results.items(), key=lambda x: x[0].value)
            },
            "status": "unhealthy" if has_failure else "healthy",
        }
        click.echo(json.dumps(doc_data, indent=2))
        if has_failure:
            sys.exit(1)
        return

    click.echo("Cortex Doctor -- Capability & Environment Diagnostics\n")
    click.echo(f"Environment: {app.config.environment}")
    click.echo(f"Adapter:     {type(app.system_adapter).__name__}\n")
    click.echo("Capability Statuses:")

    for cap, res in sorted(probe_results.items(), key=lambda x: x[0].value):
        status_label = f"[{res.status.value}]"
        mech = res.mechanism or "none"
        elev_str = "elevated" if res.has_elevation else "standard"
        if res.requires_elevation and not res.has_elevation:
            elev_str += " (elevation required)"

        click.echo(f"  {status_label:<14} {cap.value}")
        click.echo(f"    Mechanism:  {mech}")
        click.echo(f"    Privilege:  {elev_str}")
        if res.reason:
            click.echo(f"    Reason:     {res.reason}")

    if has_failure:
        click.echo("\n[ERROR] One or more capabilities failed. Review diagnostics above.", err=True)
        sys.exit(1)
    else:
        click.echo("\nCortex system diagnostics verified successfully.")


@cli.command("status")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output status in JSON format.")
@click.pass_context
def status_cmd(ctx: click.Context, as_json: bool) -> None:
    """Display runtime observer health, scheduling status, and persistence telemetry."""
    app = ctx.obj["app"]
    scheduler = app.scheduler

    # Collect observer statuses
    observers_data: dict[str, Any] = {}
    for name, obs in sorted(scheduler.observers.items()):
        health = scheduler.health(name)
        obs_meta: dict[str, Any] = {
            "name": name,
            "version": obs.version,
            "mechanism": getattr(obs, "_mechanism", "unknown"),
        }
        if health is not None:
            obs_meta["consecutive_failures"] = health.consecutive_failures
            obs_meta["last_status"] = health.last_status.value if health.last_status else "never_run"
            obs_meta["last_error_code"] = health.last_error_code or "none"
            obs_meta["last_observed_utc"] = health.last_observed_utc or "unavailable (never observed)"
            obs_meta["current_interval_seconds"] = health.current_interval_seconds
            obs_meta["is_backing_off"] = health.is_backing_off
            obs_meta["timeout_count"] = health.timeout_count
            obs_meta["skipped_overrun_count"] = health.skipped_overrun_count
            obs_meta["total_attempts"] = health.total_attempts
        else:
            obs_meta["health"] = "unavailable (unregistered health record)"
        observers_data[name] = obs_meta

    stats = app.storage_engine.stats()
    db_path = app.storage_engine._config.database_path
    db_size = db_path.stat().st_size if db_path.exists() else None
    wal_path = Path(f"{db_path.as_posix()}-wal")
    wal_size = wal_path.stat().st_size if wal_path.exists() else None

    persistence_data = {
        "state": stats.get("state", "HEALTHY").value if hasattr(stats.get("state"), "value") else str(stats.get("state", "HEALTHY")),
        "database_path": str(db_path),
        "queue_depth": stats.get("queue_depth", 0),
        "db_size_bytes": db_size,
        "wal_size_bytes": wal_size,
        "spill_dropped_count": stats.get("spill_dropped_count", 0),
    }

    if as_json:
        payload = {
            "environment": app.config.environment,
            "adapter": type(app.system_adapter).__name__,
            "is_running": app.is_running,
            "registered_observers_count": len(scheduler.observers),
            "observers": observers_data,
            "persistence": persistence_data,
        }
        click.echo(json.dumps(payload, indent=2))
        return

    click.echo("Cortex v1.0 System Status\n")
    click.echo(f"Environment:             {app.config.environment}")
    click.echo(f"System Adapter:          {type(app.system_adapter).__name__}")
    click.echo(f"Capability Sandboxing:   {'Active' if app.config.capability_sandboxing else 'Disabled'}")
    click.echo(f"Registered Observers:    {len(scheduler.observers)}")
    click.echo(f"Storage State:           {persistence_data['state']}")
    click.echo(f"Database Path:           {persistence_data['database_path']}\n")

    if not observers_data:
        click.echo("No observers registered.")
        return

    click.echo("Observer States:")
    for name, data in observers_data.items():
        click.echo(f"  - {name} (v{data['version']}) [Mechanism: {data['mechanism']}]:")
        click.echo(f"      Total Attempts:       {data.get('total_attempts', 0)}")
        click.echo(f"      Last Status:          {data.get('last_status', 'never_run')}")
        click.echo(f"      Consecutive Failures: {data.get('consecutive_failures', 0)}")
        click.echo(f"      Current Interval:     {data.get('current_interval_seconds', 'unavailable')}s")
        click.echo(f"      Backing Off:          {data.get('is_backing_off', False)}")
        click.echo(f"      Overrun Skips:        {data.get('skipped_overrun_count', 0)}")


@cli.command("timeline")
@click.option("--from", "from_iso", required=True, help="ISO start timestamp.")
@click.option("--to", "to_iso", required=True, help="ISO end timestamp.")
@click.option("--actor", "actor_id", default=None, help="Filter by actor identity.")
@click.option("--type", "event_type", default=None, help="Filter by event type.")
@click.option("--limit", type=int, default=50, help="Maximum items per page.")
@click.option("--cursor", default=None, help="Keyset pagination cursor.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def timeline_cmd(
    ctx: click.Context,
    from_iso: str,
    to_iso: str,
    actor_id: str | None,
    event_type: str | None,
    limit: int,
    cursor: str | None,
    as_json: bool,
) -> None:
    """Query chronological timeline with keyset pagination and retention coverage."""
    app = ctx.obj["app"]
    from_dt = _parse_iso(from_iso)
    to_dt = _parse_iso(to_iso)
    if from_dt is None or to_dt is None:
        raise click.BadParameter("Both --from and --to are required")

    if limit > 500:
        click.echo("Error: --limit must be <= 500", err=True)
        sys.exit(2)

    evt_type = event_type

    if actor_id:
        page = app.timeline_engine.activity_for_actor(
            actor_identity=actor_id,
            from_utc=from_dt,
            to_utc=to_dt,
            limit=limit,
            cursor=cursor,
        )
    else:
        page = app.timeline_engine.what_happened(
            from_utc=from_dt,
            to_utc=to_dt,
            event_type=evt_type,
            limit=limit,
            cursor=cursor,
        )

    if as_json:
        payload = {
            "items": [
                {
                    "item_id": it.item_id,
                    "item_kind": it.item_kind,
                    "occurred_at_utc": it.occurred_at_utc.isoformat(),
                    "event_type": it.event_type,
                    "summary": it.summary,
                    "actor_identity": it.actor_identity,
                    "actor_display_name": it.actor_display_name,
                    "episode_id": it.episode_id,
                    "details": dict(it.details),
                }
                for it in page.items
            ],
            "next_cursor": page.next_cursor,
            "total_estimated": page.total_estimated,
            "coverage": {
                "earliest_retained_utc": page.coverage.earliest_retained_utc.isoformat() if page.coverage.earliest_retained_utc else None,
                "latest_retained_utc": page.coverage.latest_retained_utc.isoformat() if page.coverage.latest_retained_utc else None,
                "requested_from_utc": page.coverage.requested_from_utc.isoformat(),
                "requested_to_utc": page.coverage.requested_to_utc.isoformat(),
                "fully_covered": page.coverage.fully_covered,
                "uncovered_reason": page.coverage.uncovered_reason,
            },
        }
        click.echo(json.dumps(payload, indent=2))
        return

    _render_honesty_banner(page.coverage)
    click.echo(f"\nTimeline ({len(page.items)} item(s)):")
    for it in page.items:
        actor_str = f" [{it.actor_display_name or it.actor_identity}]" if (it.actor_display_name or it.actor_identity) else ""
        click.echo(f"  [{it.occurred_at_utc.isoformat()}] [{it.item_kind.upper():<9}] {it.summary}{actor_str}")

    if page.next_cursor:
        click.echo(f"\nNext page cursor: {page.next_cursor}")


@cli.command("episodes")
@click.option("--state", type=click.Choice(["open", "closed"]), default=None, help="Filter by episode state.")
@click.option("--since", "since_iso", default=None, help="ISO timestamp filter.")
@click.option("--limit", type=int, default=20, help="Maximum episodes to return.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def episodes_cmd(ctx: click.Context, state: str | None, since_iso: str | None, limit: int, as_json: bool) -> None:
    """List correlated behavioral episodes."""
    app = ctx.obj["app"]
    since_dt = _parse_iso(since_iso)
    db_path = app.storage_engine._config.database_path

    coverage = app.timeline_engine._get_retention_coverage(
        table_name="episodes",
        timestamp_column="opened_at_utc",
        requested_from_utc=since_dt or datetime(1970, 1, 1, tzinfo=UTC),
        requested_to_utc=datetime(2100, 1, 1, tzinfo=UTC),
    )

    episodes: list[dict[str, Any]] = []
    if db_path.exists():
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        where_clauses: list[str] = []
        params: list[Any] = []
        if state:
            where_clauses.append("state = ?")
            params.append(state)
        if since_dt:
            where_clauses.append("opened_at_utc >= ?")
            params.append(since_dt.isoformat())
        where_str = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        sql = f"SELECT episode_id, state, opened_at_utc, closed_at_utc, event_count, detection_count, completeness, close_reason, summary FROM episodes {where_str} ORDER BY opened_at_utc DESC LIMIT ?;"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        for r in rows:
            episodes.append({
                "episode_id": r[0],
                "state": r[1],
                "opened_at_utc": r[2],
                "closed_at_utc": r[3],
                "event_count": r[4],
                "detection_count": r[5],
                "completeness": r[6],
                "close_reason": r[7],
                "summary": r[8],
            })

    if as_json:
        click.echo(json.dumps(episodes, indent=2))
        return

    _render_honesty_banner(coverage)
    click.echo(f"\nEpisodes ({len(episodes)}):")
    for ep in episodes:
        click.echo(
            f"  [{ep['opened_at_utc']}] [{ep['state'].upper():<6}] "
            f"ID: {ep['episode_id']} ({ep['event_count']} events, {ep['detection_count']} detections) -- {ep['summary']}"
        )


@cli.command("episode")
@click.argument("episode_id")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def episode_cmd(ctx: click.Context, episode_id: str, as_json: bool) -> None:
    """Display comprehensive details for a specific episode."""
    app = ctx.obj["app"]
    db_path = app.storage_engine._config.database_path
    if not db_path.exists():
        click.echo(f"Episode '{episode_id}' not found.", err=True)
        sys.exit(1)

    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    row = conn.execute(
        "SELECT episode_id, state, opened_at_utc, closed_at_utc, completeness, close_reason, summary, "
        "observed_effects_json, missing_evidence_json, contrary_evidence_json, merged_into_episode_id "
        "FROM episodes WHERE episode_id = ?;",
        (episode_id,),
    ).fetchone()

    if not row:
        conn.close()
        click.echo(f"Episode '{episode_id}' not found.", err=True)
        sys.exit(1)

    actor_rows = conn.execute(
        "SELECT actor_kind, actor_identity, actor_display_name FROM episode_actors WHERE episode_id = ?;",
        (episode_id,),
    ).fetchall()

    event_rows = conn.execute(
        "SELECT event_id FROM events WHERE episode_id = ? ORDER BY occurred_at_utc ASC;",
        (episode_id,),
    ).fetchall()

    det_rows = conn.execute(
        "SELECT detection_id FROM detections WHERE episode_id = ? ORDER BY detected_at_utc ASC;",
        (episode_id,),
    ).fetchall()
    conn.close()

    actors = [{"kind": r[0], "identity": r[1], "display_name": r[2]} for r in actor_rows]
    event_ids = [r[0] for r in event_rows]
    detection_ids = [r[0] for r in det_rows]

    ep_data = {
        "episode_id": row[0],
        "state": row[1],
        "opened_at_utc": row[2],
        "closed_at_utc": row[3],
        "completeness": row[4],
        "close_reason": row[5],
        "summary": row[6],
        "observed_effects": json.loads(row[7] or "[]"),
        "missing_evidence": json.loads(row[8] or "[]"),
        "contrary_evidence": json.loads(row[9] or "[]"),
        "merged_into_id": row[10],
        "actors": actors,
        "event_ids": event_ids,
        "detection_ids": detection_ids,
    }

    if as_json:
        click.echo(json.dumps(ep_data, indent=2))
        return

    click.echo(f"Episode: {ep_data['episode_id']}\n")
    click.echo(f"State:            {ep_data['state']}")
    click.echo(f"Opened At:        {ep_data['opened_at_utc']}")
    click.echo(f"Closed At:        {ep_data['closed_at_utc'] or 'open'}")
    click.echo(f"Completeness:     {ep_data['completeness']}")
    click.echo(f"Summary:          {ep_data['summary']}\n")
    click.echo("Actors:")
    for a in actors:
        click.echo(f"  - {a['identity']} ({a['display_name']})")
    click.echo(f"\nEvents ({len(event_ids)}): {', '.join(event_ids[:10])}")
    click.echo(f"Detections ({len(detection_ids)}): {', '.join(detection_ids)}")
    if ep_data["missing_evidence"]:
        click.echo(f"Missing Evidence: {', '.join(ep_data['missing_evidence'])}")
    if ep_data["contrary_evidence"]:
        click.echo(f"Contrary Evidence: {', '.join(ep_data['contrary_evidence'])}")


@cli.command("similar")
@click.argument("episode_id")
@click.option("--limit", type=int, default=10, help="Maximum similar episodes.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def similar_cmd(ctx: click.Context, episode_id: str, limit: int, as_json: bool) -> None:
    """Find structurally similar episodes with integer scores and ordinal bands."""
    app = ctx.obj["app"]
    similar_list = app.timeline_engine.similar_episodes(episode_id=episode_id, limit=limit)

    if as_json:
        payload = [
            {
                "episode_id": s.episode_id,
                "score": s.score,
                "band": s.band.value,
                "primary_actor_match": s.primary_actor_match,
                "event_type_jaccard_score": s.event_type_jaccard_score,
                "shared_rules_score": s.shared_rules_score,
                "duration_bucket_score": s.duration_bucket_score,
            }
            for s in similar_list
        ]
        click.echo(json.dumps(payload, indent=2))
        return

    click.echo(f"Episodes similar to '{episode_id}' ({len(similar_list)}):\n")
    for s in similar_list:
        click.echo(f"  - Episode: {s.episode_id} [Score: {s.score}, Band: {s.band.value}]")
        click.echo(f"    Actor match: {s.primary_actor_match}, Jaccard: {s.event_type_jaccard_score}")


@cli.command("recurrence")
@click.option("--rule", "rule_id", default=None, help="Filter by detection rule ID.")
@click.option("--scope", "scope_key", default=None, help="Filter by scope key.")
@click.option("--actor", "actor_id", default=None, help="Filter by actor identity.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def recurrence_cmd(ctx: click.Context, rule_id: str | None, scope_key: str | None, actor_id: str | None, as_json: bool) -> None:
    """Query recurrence of a pattern with three-valued honesty (yes, no, unknown)."""
    app = ctx.obj["app"]
    now_dt = datetime.fromisoformat(app.clock.now_utc_iso())
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)

    ans = app.timeline_engine.has_happened_before(
        rule_id=rule_id or "",
        scope_key=scope_key or "*",
        before_utc=now_dt,
    )

    if as_json:
        payload = {
            "answer": ans.answer,
            "occurrence_count": ans.occurrence_count,
            "first_seen_utc": ans.first_seen_utc.isoformat() if ans.first_seen_utc else None,
            "last_seen_utc": ans.last_seen_utc.isoformat() if ans.last_seen_utc else None,
            "coverage": {
                "earliest_retained_utc": ans.coverage.earliest_retained_utc.isoformat() if ans.coverage.earliest_retained_utc else None,
                "latest_retained_utc": ans.coverage.latest_retained_utc.isoformat() if ans.coverage.latest_retained_utc else None,
                "requested_from_utc": ans.coverage.requested_from_utc.isoformat(),
                "requested_to_utc": ans.coverage.requested_to_utc.isoformat(),
                "fully_covered": ans.coverage.fully_covered,
                "uncovered_reason": ans.coverage.uncovered_reason,
            },
        }
        click.echo(json.dumps(payload, indent=2))
        return

    _render_honesty_banner(ans.coverage)
    click.echo(f"\nRecurrence Answer: {ans.answer.upper()}")
    click.echo(f"Total Matches:     {ans.occurrence_count}")
    if ans.last_seen_utc:
        click.echo(f"Latest Match:      {ans.last_seen_utc.isoformat()}")


@cli.command("replay")
@click.argument("scenario_path", type=click.Path(), required=False, default=None)
@click.option("--from", "from_iso", default=None, help="ISO start timestamp for DB replay.")
@click.option("--to", "to_iso", default=None, help="ISO end timestamp for DB replay.")
@click.option("--allow-schema-drift", is_flag=True, default=False, help="Allow replaying legacy schema versions.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output in JSON format.")
@click.pass_context
def replay_cmd(
    ctx: click.Context,
    scenario_path: str | None,
    from_iso: str | None,
    to_iso: str | None,
    allow_schema_drift: bool,
    as_json: bool,
) -> None:
    """Replay observations from a JSON scenario file or stored database range."""
    if scenario_path:
        # Phase 2 Scenario File Replay
        from cortex_v1.core.replay import ReplayEngine, load_scenario

        scenario = load_scenario(scenario_path)
        engine = ReplayEngine()
        result = engine.run(scenario)

        if as_json:
            click.echo(result.canonical_output())
            return

        click.echo(f"Replay Scenario: {scenario.scenario_name}\n")
        click.echo(f"Description:     {scenario.description}")
        click.echo(f"Observations:    {len(scenario.observations)}")
        click.echo(f"Events Emitted:  {len(result.events)}")
        click.echo(f"Detections:      {len(result.detections)}\n")

        if result.detections:
            click.echo("Triggered Detections:")
            for d in result.detections:
                click.echo(f"  [{d.severity.value.upper():<6}] ({d.confidence.value}) {d.rule_id}: {d.summary}")
        else:
            click.echo("No detections triggered.")
        return

    if from_iso and to_iso:
        # Phase 3 Stored Database Replay
        app = ctx.obj["app"]
        from_dt = _parse_iso(from_iso)
        to_dt = _parse_iso(to_iso)
        if from_dt is None or to_dt is None:
            raise click.BadParameter("Invalid ISO range")

        req = ReplayRequest(
            from_utc=from_dt,
            to_utc=to_dt,
            detector_config_fingerprint="cortex-v1-default",
            allow_schema_drift=allow_schema_drift,
        )
        db_path = app.storage_engine._config.database_path
        stored_engine = StoredEvidenceReplayEngine(db_path)

        try:
            res = stored_engine.replay(req)
        except SchemaDriftError as err:
            click.echo(f"[ERROR] Schema drift detected: {err}", err=True)
            sys.exit(1)

        if as_json:
            payload = {
                "events_replayed": res.events_replayed,
                "detections_produced_count": len(res.detections_produced),
                "episodes_produced_count": len(res.episodes_produced),
                "matched_stored_detection_ids": list(res.matched_stored_detection_ids),
                "unmatched_stored_detection_ids": list(res.unmatched_stored_detection_ids),
                "new_detection_ids": list(res.new_detection_ids),
                "output_fingerprint": res.output_fingerprint,
                "schema_versions_seen": list(res.schema_versions_seen),
                "drift_notes": list(res.drift_notes),
            }
            click.echo(json.dumps(payload, indent=2))
            return

        _render_honesty_banner(res.coverage)
        click.echo("\nStored Replay Execution Result:")
        click.echo(f"  Events Replayed:     {res.events_replayed}")
        click.echo(f"  Detections Produced: {len(res.detections_produced)}")
        click.echo(f"  Episodes Produced:   {len(res.episodes_produced)}")
        click.echo(f"  Matched Detections:  {len(res.matched_stored_detection_ids)}")
        click.echo(f"  Output Fingerprint:  {res.output_fingerprint}")
        if res.drift_notes:
            click.echo(f"  Drift Notes:         {len(res.drift_notes)} record(s) drifted")
        return


    raise click.BadParameter("Provide either a SCENARIO_PATH or both --from and --to timestamps.")


@cli.group("db")
def db_group() -> None:
    """Operator database maintenance, verification, and inspection."""


@db_group.command("stats")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output statistics in JSON format.")
@click.pass_context
def db_stats_cmd(ctx: click.Context, as_json: bool) -> None:
    """Display storage database metrics, file sizes, and table row counts."""
    app = ctx.obj["app"]
    stats = app.storage_engine.stats()
    db_path = app.storage_engine._config.database_path

    # Row counts
    row_counts: dict[str, int] = {}
    if db_path.exists():
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        for tbl in ("observations", "events", "detections", "episodes", "health_metrics"):
            try:
                row_counts[tbl] = conn.execute(f"SELECT count(*) FROM {tbl};").fetchone()[0]
            except Exception:
                row_counts[tbl] = 0
        conn.close()

    db_size = db_path.stat().st_size if db_path.exists() else 0
    wal_path = Path(f"{db_path.as_posix()}-wal")
    wal_size = wal_path.stat().st_size if wal_path.exists() else 0

    stats_data = {
        "state": stats.get("state", "HEALTHY").value if hasattr(stats.get("state"), "value") else str(stats.get("state", "HEALTHY")),
        "database_path": str(db_path),
        "database_size_bytes": db_size,
        "wal_size_bytes": wal_size,
        "queue_depth": stats.get("queue_depth", 0),
        "row_counts": row_counts,
    }

    if as_json:
        click.echo(json.dumps(stats_data, indent=2))
        return

    click.echo("Cortex Storage Statistics\n")
    click.echo(f"Database Path:   {stats_data['database_path']}")
    click.echo(f"Storage State:   {stats_data['state']}")
    click.echo(f"Database Size:   {db_size} bytes")
    click.echo(f"WAL File Size:   {wal_size} bytes")
    click.echo(f"Queue Depth:     {stats_data['queue_depth']}\n")
    click.echo("Table Row Counts:")
    for tbl, count in row_counts.items():
        click.echo(f"  {tbl:<16}: {count}")


@db_group.command("checkpoint")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output outcome in JSON format.")
@click.pass_context
def db_checkpoint_cmd(ctx: click.Context, as_json: bool) -> None:
    """Trigger a WAL checkpoint to truncate or merge the WAL file."""
    app = ctx.obj["app"]
    db_path = app.storage_engine._config.database_path
    if not db_path.exists():
        click.echo("Database file does not exist.", err=True)
        sys.exit(1)

    conn = sqlite3.connect(str(db_path))
    res = conn.execute("PRAGMA wal_checkpoint(TRUNCATE);").fetchall()
    conn.close()

    if as_json:
        click.echo(json.dumps({"status": "ok", "checkpoint_result": res}))
        return

    click.echo(f"WAL Checkpoint completed successfully on '{db_path}'. Result: {res}")


@db_group.command("integrity-check")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output outcome in JSON format.")
@click.pass_context
def db_integrity_check_cmd(ctx: click.Context, as_json: bool) -> None:
    """Run PRAGMA integrity_check against the storage database."""
    app = ctx.obj["app"]
    db_path = app.storage_engine._config.database_path
    if not db_path.exists():
        click.echo("Database file does not exist.", err=True)
        sys.exit(1)

    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    rows = conn.execute("PRAGMA integrity_check;").fetchall()
    conn.close()

    is_ok = len(rows) == 1 and rows[0][0] == "ok"

    if as_json:
        click.echo(json.dumps({"integrity": "ok" if is_ok else "corrupt", "details": [r[0] for r in rows]}))
        if not is_ok:
            sys.exit(1)
        return

    if is_ok:
        click.echo("PRAGMA integrity_check passed: ok")
    else:
        click.echo("[ERROR] Database corruption detected:\n" + "\n".join(r[0] for r in rows), err=True)
        sys.exit(1)


@db_group.command("prune")
@click.option("--dry-run", is_flag=True, default=False, help="Calculate deletions without applying them.")
@click.option("--confirm", is_flag=True, default=False, help="Confirm live pruning execution.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output outcome in JSON format.")
@click.pass_context
def db_prune_cmd(ctx: click.Context, dry_run: bool, confirm: bool, as_json: bool) -> None:
    """Prune expired observations and events according to retention policy."""
    if not dry_run and not confirm:
        click.echo("[ERROR] Pruning modifies the database. Pass --confirm or use --dry-run.", err=True)
        sys.exit(1)

    app = ctx.obj["app"]
    pruner = RetentionPruner(
        engine=app.storage_engine,
        config=RetentionConfig(),
        clock=app.clock,
    )
    res = pruner.prune()

    if as_json:
        click.echo(json.dumps(res, indent=2))
        return

    click.echo(f"Retention Prune ({'DRY RUN' if dry_run else 'EXECUTED'}):")
    for tbl, count in res.items():
        click.echo(f"  {tbl:<16}: {count} row(s) {'would be ' if dry_run else ''}deleted")


@cli.command("self")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output snapshot in JSON format.")
@click.pass_context
def self_cmd(ctx: click.Context, as_json: bool) -> None:
    """Display Cortex internal resource consumption and ADR-012 budget facts."""
    app = ctx.obj["app"]
    now_dt = datetime.fromisoformat(app.clock.now_utc_iso())
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)

    snapshot = app.selfmon_collector.collect_snapshot(now_dt)
    if snapshot is None:
        click.echo("Self-metrics snapshot currently unavailable.", err=True)
        sys.exit(1)

    budget_facts = app.selfmon_collector.evaluate_budget_facts(snapshot)

    if as_json:
        payload = {
            "captured_at_utc": snapshot.captured_at_utc.isoformat(),
            "process_cpu_percent": snapshot.process_cpu_percent,
            "process_rss_bytes": snapshot.process_rss_bytes,
            "thread_count": snapshot.thread_count,
            "open_file_count": snapshot.open_file_count,
            "storage_state": snapshot.storage_state.value if hasattr(snapshot.storage_state, "value") else str(snapshot.storage_state),
            "database_size_bytes": snapshot.database_size_bytes,
            "wal_size_bytes": snapshot.wal_size_bytes,
            "budget_facts": list(budget_facts),
            "notes": list(snapshot.notes),
        }
        click.echo(json.dumps(payload, indent=2))
        return

    click.echo(f"Cortex Self-Monitoring Snapshot [{snapshot.captured_at_utc.isoformat()}]\n")
    click.echo(f"CPU Utilization: {snapshot.process_cpu_percent if snapshot.process_cpu_percent is not None else 'unavailable'}%")
    click.echo(f"RSS Memory:      {snapshot.process_rss_bytes} bytes" if snapshot.process_rss_bytes else "RSS Memory:      unavailable")
    click.echo(f"Threads:         {snapshot.thread_count}")
    click.echo(f"Open Files:      {snapshot.open_file_count if snapshot.open_file_count is not None else 'unobservable (permission required)'}")
    click.echo(f"Storage State:   {snapshot.storage_state.value if hasattr(snapshot.storage_state, 'value') else snapshot.storage_state}\n")

    if budget_facts:
        click.echo("ADR-012 Budget Comparisons:")
        for fact in budget_facts:
            click.echo(f"  - {fact}")
    else:
        click.echo("ADR-012 Budget: Within bounds (cortexd <0.5% CPU, <45MB RSS).")


@cli.group("events")
def events_group() -> None:
    """Event bus stream inspection and telemetry."""


@events_group.command("tail")
@click.option("--count", "-n", type=int, default=20, help="Number of recent events to display.")
@click.option("--lane", type=click.Choice(["critical", "metric"]), default=None, help="Filter by event lane.")
@click.option("--source", type=click.Choice(["db", "ring"]), default="db", help="Event source (db or ring).")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output events in JSON format.")
@click.pass_context
def events_tail(ctx: click.Context, count: int, lane: str | None, source: str, as_json: bool) -> None:
    """Display recent events from database or in-memory ring buffer."""
    app = ctx.obj["app"]
    lane_enum = EventLane(lane) if lane else None

    if source == "ring":
        events = app.event_buffer.recent(limit=count, lane=lane_enum)
        if as_json:
            payload = [json.loads(canonical_json(e)) for e in events]
            click.echo(json.dumps(payload, indent=2))
            return

        click.echo(f"Recent Events [Source: Ring Buffer] (tail {len(events)}):\n")
        for e in events:
            actor_name = e.actor.display_name if e.actor else "system"
            click.echo(f"  [{e.occurred_at_utc.isoformat()}] {e.event_type.value:<25} ({e.lane.value}) by {actor_name}")
        return

    # Source == db
    db_path = app.storage_engine._config.database_path
    events_data: list[dict[str, Any]] = []
    if db_path.exists():
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        rows = conn.execute(
            "SELECT event_id, event_type, occurred_at_utc, lane, payload_json FROM events ORDER BY occurred_at_utc DESC, event_id DESC LIMIT ?;",
            (count,),
        ).fetchall()
        conn.close()
        for r in rows:
            events_data.append({
                "event_id": r[0],
                "event_type": r[1],
                "occurred_at_utc": r[2],
                "lane": r[3],
                "payload": json.loads(r[4]),
            })

    if as_json:
        click.echo(json.dumps(events_data, indent=2))
        return

    coverage = app.timeline_engine._get_retention_coverage(
        table_name="events",
        timestamp_column="occurred_at_utc",
        requested_from_utc=datetime(1970, 1, 1, tzinfo=UTC),
        requested_to_utc=datetime(2100, 1, 1, tzinfo=UTC),
    )
    _render_honesty_banner(coverage)
    click.echo(f"\nRecent Events [Source: Database] ({len(events_data)}):\n")
    for ed in events_data:
        click.echo(f"  [{ed['occurred_at_utc']}] {ed['event_type']:<25} ({ed['lane']}) ID: {ed['event_id']}")


@events_group.command("stats")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output statistics in JSON format.")
@click.pass_context
def events_stats(ctx: click.Context, as_json: bool) -> None:
    """Display event bus and ring buffer telemetry."""
    app = ctx.obj["app"]
    bus_stats = app.event_bus.stats()
    buf_stats = app.event_buffer.stats()

    stats_data: dict[str, Any] = {
        "events_published": {
            EventLane.CRITICAL.value: bus_stats.events_published.get(EventLane.CRITICAL, 0),
            EventLane.METRIC.value: bus_stats.events_published.get(EventLane.METRIC, 0),
        },
        "events_delivered": sum(bus_stats.events_delivered.values()),
        "events_coalesced": sum(bus_stats.events_coalesced.values()),
        "events_dropped": sum(bus_stats.events_dropped.values()),
        "quarantined_subscribers": list(bus_stats.quarantined_subscribers),
        "backpressure_waits": bus_stats.backpressure_waits,
        "backpressure_timeouts": bus_stats.backpressure_timeouts,
        "buffer": buf_stats,
    }

    if as_json:
        click.echo(json.dumps(stats_data, indent=2))
        return

    click.echo("Event Backbone Statistics\n")
    click.echo(f"Critical Published: {stats_data['events_published']['critical']}")
    click.echo(f"Metric Published:   {stats_data['events_published']['metric']}")
    click.echo(f"Coalesced Events:   {stats_data['events_coalesced']}")
    click.echo(f"Dropped Events:     {stats_data['events_dropped']}")
    click.echo(f"Buffer Appended:    {buf_stats['total_appended']} (current: {buf_stats['current_size']})")


@cli.group("detect")
def detect_group() -> None:
    """Detection engine inspection and alert telemetry."""


@detect_group.command("tail")
@click.option("--count", "-n", type=int, default=10, help="Number of recent detections to display.")
@click.option("--severity", type=click.Choice(["info", "low", "medium", "high"]), default=None, help="Filter by severity.")
@click.option("--source", type=click.Choice(["db", "ring"]), default="db", help="Detection source (db or ring).")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output detections in JSON format.")
@click.pass_context
def detect_tail(ctx: click.Context, count: int, severity: str | None, source: str, as_json: bool) -> None:
    """Display recent detections from database or ring buffer."""
    app = ctx.obj["app"]
    sev_enum = Severity(severity) if severity else None

    if source == "ring":
        detections = app.detection_buffer.recent(limit=count, severity=sev_enum)
        if as_json:
            payload = [
                {
                    "detection_id": d.detection_id,
                    "rule_id": d.rule_id,
                    "scope_key": d.scope_key,
                    "severity": d.severity.value,
                    "confidence": d.confidence.value,
                    "detected_at_utc": d.detected_at_utc.isoformat(),
                    "summary": d.summary,
                    "recurrence_count": d.recurrence_count,
                    "evidence_count": len(d.evidence),
                }
                for d in detections
            ]
            click.echo(json.dumps(payload, indent=2))
            return

        click.echo(f"Recent Detections [Source: Ring Buffer] (tail {len(detections)}):\n")
        for d in detections:
            click.echo(f"  [{d.detected_at_utc.isoformat()}] [{d.severity.value.upper():<6}] ({d.confidence.value}) {d.rule_id}: {d.summary}")
        return

    # Source == db
    db_path = app.storage_engine._config.database_path
    dets_data: list[dict[str, Any]] = []
    if db_path.exists():
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        rows = conn.execute(
            "SELECT detection_id, rule_id, scope_key, severity, confidence, detected_at_utc, summary, recurrence_count FROM detections ORDER BY detected_at_utc DESC, detection_id DESC LIMIT ?;",
            (count,),
        ).fetchall()
        conn.close()
        for r in rows:
            dets_data.append({
                "detection_id": r[0],
                "rule_id": r[1],
                "scope_key": r[2],
                "severity": r[3],
                "confidence": r[4],
                "detected_at_utc": r[5],
                "summary": r[6],
                "recurrence_count": r[7],
            })

    if as_json:
        click.echo(json.dumps(dets_data, indent=2))
        return

    coverage = app.timeline_engine._get_retention_coverage(
        table_name="detections",
        timestamp_column="detected_at_utc",
        requested_from_utc=datetime(1970, 1, 1, tzinfo=UTC),
        requested_to_utc=datetime(2100, 1, 1, tzinfo=UTC),
    )
    _render_honesty_banner(coverage)
    click.echo(f"\nRecent Detections [Source: Database] ({len(dets_data)}):\n")
    for d in dets_data:
        click.echo(f"  [{d['detected_at_utc']}] [{d['severity'].upper():<6}] ({d['confidence']}) {d['rule_id']}: {d['summary']}")


@detect_group.command("stats")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output statistics in JSON format.")
@click.pass_context
def detect_stats(ctx: click.Context, as_json: bool) -> None:
    """Display detection engine and suppressor telemetry."""
    app = ctx.obj["app"]
    engine_stats = app.detection_engine.stats()
    supp_stats = app.suppressor.stats()
    buf_stats = app.detection_buffer.stats()

    stats_data: dict[str, Any] = {
        "engine": engine_stats,
        "suppressor": supp_stats,
        "buffer": buf_stats,
    }

    if as_json:
        click.echo(json.dumps(stats_data, indent=2))
        return

    click.echo("Detection Engine Statistics\n")
    click.echo(f"Total Detectors:    {engine_stats['total_detectors']}")
    click.echo(f"Total Emitted:      {engine_stats['total_detections_emitted']}")
    click.echo(f"Suppressed Alerts:  {supp_stats['total_suppressed']}")
    click.echo(f"Flushed Alerts:     {supp_stats['total_flushed']}")
    click.echo(f"Active Scopes:      {supp_stats['active_scopes']}")


@cli.group("plugins")
def plugins() -> None:
    """Manage Cortex plugins."""


@plugins.command("list")
@click.pass_context
def plugins_list(ctx: click.Context) -> None:
    """List discovered plugins and their declared capabilities."""
    app = ctx.obj["app"]
    manifests = app.plugin_loader.discover()

    if not manifests:
        click.echo("No plugins discovered in plugins directory.")
        return

    click.echo(f"Discovered {len(manifests)} plugin(s):")
    for name, manifest in manifests.items():
        caps_str = ", ".join(c.value for c in manifest.capabilities) if manifest.capabilities else "none"
        click.echo(f"  - {name} v{manifest.version} [{manifest.module_type}]")
        click.echo(f"      Capabilities: {caps_str}")
        if manifest.description:
            click.echo(f"      Description: {manifest.description}")


@plugins.command("load")
@click.argument("plugin_name")
@click.pass_context
def plugins_load(ctx: click.Context, plugin_name: str) -> None:
    """Load and validate a specific plugin."""
    app = ctx.obj["app"]
    try:
        app.plugin_loader.load(plugin_name)
        click.echo(f"Successfully loaded plugin: {plugin_name}")
    except UnauthorizedPluginError as e:
        click.echo(f"Plugin authorization failed: {e}", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"Failed to load plugin '{plugin_name}': {e}", err=True)
        sys.exit(1)


@cli.command("version")
def show_version() -> None:
    """Show Cortex version and platform information."""
    click.echo("Cortex v1.0.0")


@cli.group("config")
def config_group() -> None:
    """Configuration inspection and management."""


@config_group.command("show")
@click.pass_context
def config_show(ctx: click.Context) -> None:
    """Show current configuration."""
    app = ctx.obj["app"]
    for k, v in app.config.to_dict().items():
        click.echo(f"  {k}: {v}")


@config_group.command("export")
@click.option("--format", "fmt", type=click.Choice(["toml", "json"]), default="toml")
@click.option("--output", "out_path", type=click.Path(), default=None)
@click.pass_context
def config_export(ctx: click.Context, fmt: str, out_path: str | None) -> None:
    """Export configuration to TOML or JSON file."""
    app = ctx.obj["app"]
    target_path = Path(out_path) if out_path else app.config.config_dir / f"config.{fmt}"

    if fmt == "toml":
        app.config.save(target_path)
    elif fmt == "json":
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(app.config.to_dict(), f, indent=2)

    click.echo(f"Configuration exported to '{target_path}'.")


# ── Extension point 2: P4.5, P4.6 & P4.9 CLI commands (additive; do NOT modify above) ──
register_read_commands(cli)
cli.add_command(explain_cmd)
cli.add_command(export_cmd)
cli.add_command(tui_command)
cli.add_command(reason_cmd)
cli.add_command(model_cmd)
cli.add_command(recommendations_cmd)
cli.add_command(action_cli)
# ── End extension point 2 ──





def main() -> None:
    """CLI entry point for console scripts."""
    cli(obj={})


if __name__ == "__main__":
    main()