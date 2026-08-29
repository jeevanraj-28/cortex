"""Phase 5 CLI ``cortex model`` command group (§F.14).

Provides:
- ``cortex model status [--json]``
"""
from __future__ import annotations

import click

from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.reasoning.providers.null import NullReasoner

__all__ = ["model_cmd"]


@click.group("model")
def model_cmd() -> None:
    """Inspect and manage local reasoning models (§F.14)."""
    pass


@model_cmd.command("status")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output canonical JSON.")
@click.pass_context
def model_status_cmd(ctx: click.Context, as_json: bool) -> None:
    """Probe and display local model provider status."""
    provider = NullReasoner()
    probe = provider.probe()

    out_dict = {
        "provider_id": probe.provider_id,
        "provider_version": probe.provider_version,
        "model_status": probe.status.value,
        "model_name": probe.model_name,
        "model_digest": probe.model_digest,
        "detail": probe.detail,
    }

    if as_json:
        click.echo(canonical_json(out_dict))
    else:
        click.echo("MODEL PROVIDER STATUS")
        click.echo(f"Provider:     {probe.provider_id} ({probe.provider_version})")
        click.echo(f"Status:       {probe.status.value.upper()}")
        click.echo(f"Model Name:   {probe.model_name or '(none)'}")
        click.echo(f"Model Digest: {probe.model_digest or '(none)'}")
        click.echo(f"Detail:       {probe.detail}")
