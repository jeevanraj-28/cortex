from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import click

from cortex_v1.core.bootstrap import create_app
from cortex_v1.core.contracts import CapabilityStatus
from cortex_v1.core.detection.contracts import Severity
from cortex_v1.core.events.envelope import EventLane
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.plugins import UnauthorizedPluginError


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
    """Display runtime observer health and scheduling status."""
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

    if as_json:
        payload = {
            "environment": app.config.environment,
            "adapter": type(app.system_adapter).__name__,
            "is_running": app.is_running,
            "registered_observers_count": len(scheduler.observers),
            "observers": observers_data,
        }
        click.echo(json.dumps(payload, indent=2))
        return

    click.echo("Cortex v1.0 System Status\n")
    click.echo(f"Environment:             {app.config.environment}")
    click.echo(f"System Adapter:          {type(app.system_adapter).__name__}")
    click.echo(f"Capability Sandboxing:   {'Active' if app.config.capability_sandboxing else 'Disabled'}")
    click.echo(f"Registered Observers:    {len(scheduler.observers)}\n")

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


@cli.group()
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


@cli.group("events")
def events_group() -> None:
    """Event bus stream inspection and telemetry."""


@events_group.command("tail")
@click.option("--count", "-n", type=int, default=20, help="Number of recent events to display.")
@click.option("--lane", type=click.Choice(["critical", "metric"]), default=None, help="Filter by event lane.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output events in JSON format.")
@click.pass_context
def events_tail(ctx: click.Context, count: int, lane: str | None, as_json: bool) -> None:
    """Display recent events from the in-memory event ring buffer."""
    app = ctx.obj["app"]
    lane_enum = EventLane(lane) if lane else None
    events = app.event_buffer.recent(limit=count, lane=lane_enum)

    if as_json:
        payload = [json.loads(canonical_json(e)) for e in events]
        click.echo(json.dumps(payload, indent=2))
        return

    click.echo(f"Recent Events (tail {len(events)}):\n")
    for e in events:
        actor_name = e.actor.display_name if e.actor else "system"
        click.echo(f"  [{e.occurred_at_utc.isoformat()}] {e.event_type.value:<25} ({e.lane.value}) by {actor_name}")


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
@click.option("--json", "as_json", is_flag=True, default=False, help="Output detections in JSON format.")
@click.pass_context
def detect_tail(ctx: click.Context, count: int, severity: str | None, as_json: bool) -> None:
    """Display recent detections from the in-memory detection ring buffer."""
    app = ctx.obj["app"]
    sev_enum = Severity(severity) if severity else None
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

    click.echo(f"Recent Detections (tail {len(detections)}):\n")
    for d in detections:
        click.echo(f"  [{d.detected_at_utc.isoformat()}] [{d.severity.value.upper():<6}] ({d.confidence.value}) {d.rule_id}: {d.summary}")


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


@cli.command("replay")
@click.argument("scenario_path", type=click.Path(exists=True))
@click.option("--json", "as_json", is_flag=True, default=False, help="Output results in JSON format.")
def replay_cmd(scenario_path: str, as_json: bool) -> None:
    """Replay a recorded observation scenario deterministically."""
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


def main() -> None:
    """CLI entry point for console scripts."""
    cli(obj={})


if __name__ == "__main__":
    main()