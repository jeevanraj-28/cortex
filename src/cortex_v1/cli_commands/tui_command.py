"""CLI `tui` command launching Textual terminal user interface (§F.11, §F.12).
"""
from __future__ import annotations

import sys
from pathlib import Path

import click

from cortex_v1.presentation.sanitize import sanitize_display

_EXIT_DAEMON_UNREACHABLE = 3
_EXIT_TUI_EXTRA_MISSING = 7


@click.command(name="tui")
@click.option("--url", default="http://127.0.0.1:8787", help="Cortex API base URL.")
@click.option("--token", default=None, help="Cortex API token (or read from var/api_token).")
@click.pass_context
def tui_command(ctx: click.Context, url: str, token: str | None) -> None:
    """Launch the interactive Cortex Terminal User Interface (TUI)."""
    # 1. Check if Textual is installed
    try:
        import textual  # noqa: F401
    except ImportError:
        click.echo("E_TUI_EXTRA_MISSING: textual extra not installed (pip install cortex-v1[tui])", err=True)
        sys.exit(_EXIT_TUI_EXTRA_MISSING)

    # 2. Resolve token if not explicitly provided
    resolved_token = token
    if resolved_token is None:
        token_file = Path("var/api_token")
        if token_file.exists():
            try:
                resolved_token = token_file.read_text(encoding="utf-8").strip()
            except Exception:
                pass

    # 3. Check daemon reachability via Health endpoint probe
    from cortex_v1.client.api_client import CortexClient
    from cortex_v1.tui.app import CortexApp

    client = CortexClient(base_url=url, token=resolved_token)
    try:
        health = client.health()
        if health.get("status") != "ok":
            click.echo(f"E_DAEMON_UNREACHABLE: daemon returned unhealthy status on {sanitize_display(url)}", err=True)
            sys.exit(_EXIT_DAEMON_UNREACHABLE)
    except Exception:
        click.echo(f"E_DAEMON_UNREACHABLE: daemon is not running on {sanitize_display(url)}", err=True)
        sys.exit(_EXIT_DAEMON_UNREACHABLE)

    # 4. Launch Textual App
    app = CortexApp(client=client)
    app.run()
