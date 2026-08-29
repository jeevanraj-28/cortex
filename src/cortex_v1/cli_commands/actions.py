"""Phase 5 CLI ``cortex action`` command family (§F.14, P5.15).

TRUST: Local confirmation required for action approval and execution.
"""
from __future__ import annotations

import json
import sqlite3
import sys

import click

from cortex_v1.actions.approval import (
    Approval,
    issue_approval,
)
from cortex_v1.actions.audit import (
    verify_audit_chain,
)
from cortex_v1.actions.executor import ActionExecutor
from cortex_v1.core.clock import SystemClock
from cortex_v1.core.configuration import AppConfiguration
from cortex_v1.core.storage.repositories.action_repository import (
    ActionRepository,
)

__all__ = ["action_cli", "actions_cmd"]


def _get_connection(ctx: click.Context) -> sqlite3.Connection | None:
    """Acquire a sqlite3 connection from click context."""
    db_path = ctx.obj.get("db") if isinstance(ctx.obj, dict) else None
    if db_path:
        try:
            return sqlite3.connect(db_path)
        except Exception:
            return None
    return None


@click.group(name="action")
def action_cli() -> None:
    """Inspect, preview, approve, and execute controlled actions (§F.14)."""


@action_cli.command(name="list")
@click.option("--limit", type=int, default=50, help="Maximum number of proposals to display.")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output raw JSON format.")
@click.pass_context
def action_list(ctx: click.Context, limit: int, as_json: bool) -> None:
    """List action proposals and execution status."""
    conn = _get_connection(ctx)
    if conn is None:
        click.echo("Error: Unable to connect to storage database.", err=True)
        sys.exit(1)

    repo = ActionRepository(conn)
    proposals = repo.list_proposals(limit=limit)

    if as_json:
        click.echo(json.dumps([p.as_payload() for p in proposals], indent=2))
        return

    if not proposals:
        click.echo("No action proposals found.")
        return

    click.echo(f"{'PROPOSAL ID':<20} {'ACTION TYPE':<24} {'RISK TIER':<16} {'CREATED AT':<27}")
    click.echo("-" * 90)
    for p in proposals:
        click.echo(f"{p.proposal_id:<20} {p.action_type.value:<24} {p.risk_tier.value:<16} {p.created_at_utc:<27}")


@action_cli.command(name="show")
@click.argument("proposal_id")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output raw JSON format.")
@click.pass_context
def action_show(ctx: click.Context, proposal_id: str, as_json: bool) -> None:
    """Show proposal details and full audit chain verification."""
    conn = _get_connection(ctx)
    if conn is None:
        click.echo("Error: Unable to connect to storage database.", err=True)
        sys.exit(1)

    repo = ActionRepository(conn)
    proposal = repo.get_proposal(proposal_id)
    if proposal is None:
        click.echo(f"Error: Action proposal '{proposal_id}' not found.", err=True)
        sys.exit(1)

    audit_entries = repo.get_audit_entries(proposal_id=proposal_id)
    mismatch_seq = verify_audit_chain(audit_entries)

    if as_json:
        click.echo(
            json.dumps(
                {
                    "proposal": proposal.as_payload(),
                    "audit_trail": [
                        {
                            "sequence": e.sequence,
                            "recorded_at_utc": e.recorded_at_utc,
                            "entry_kind": e.entry_kind,
                            "decision": e.decision,
                            "reason": e.reason,
                            "entry_hash": e.entry_hash,
                        }
                        for e in audit_entries
                    ],
                    "audit_chain_verified": mismatch_seq is None,
                },
                indent=2,
            )
        )
        return

    click.echo(f"Proposal ID:   {proposal.proposal_id}")
    click.echo(f"Action Type:   {proposal.action_type.value}")
    click.echo(f"Risk Tier:     {proposal.risk_tier.value}")
    click.echo(f"Actor:         {proposal.actor}")
    click.echo(f"Created:       {proposal.created_at_utc}")
    click.echo(f"Audit Chain:   {'VERIFIED INTACT' if mismatch_seq is None else f'TAMPERED AT SEQ {mismatch_seq}'}")


@action_cli.command(name="approve")
@click.argument("proposal_id")
@click.option("--confirm", is_flag=True, default=False, help="Explicit local operator confirmation.")
@click.pass_context
def action_approve(ctx: click.Context, proposal_id: str, confirm: bool) -> None:
    """Approve an action proposal locally."""
    if not confirm:
        click.echo("Error: Local confirmation flag '--confirm' is required to approve actions.", err=True)
        sys.exit(1)

    conn = _get_connection(ctx)
    if conn is None:
        click.echo("Error: Unable to connect to storage database.", err=True)
        sys.exit(1)

    repo = ActionRepository(conn)
    proposal = repo.get_proposal(proposal_id)
    if proposal is None:
        click.echo(f"Error: Action proposal '{proposal_id}' not found.", err=True)
        sys.exit(1)

    clock = SystemClock()
    now_utc = clock.now_utc()
    approval = issue_approval(
        proposal,
        approver_identity="local_cli_operator",
        ttl_seconds=300,
        now_utc=now_utc,
    )
    repo.insert_approval(approval)

    click.echo(f"Approved proposal '{proposal_id}'.")
    click.echo(f"Approval Token: {approval.token}")
    click.echo(f"Expires At:     {approval.expires_at_utc}")


def actions_cmd(
    args: list[str],
    *,
    repo: ActionRepository | None = None,
    config: AppConfiguration | None = None,
) -> int:
    """Programmatic entry point for `cortex action` CLI."""
    import argparse
    parser = argparse.ArgumentParser(prog="cortex action")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    list_p = subparsers.add_parser("list")
    list_p.add_argument("--limit", type=int, default=50)
    list_p.add_argument("--json", action="store_true")

    show_p = subparsers.add_parser("show")
    show_p.add_argument("id", type=str)
    show_p.add_argument("--json", action="store_true")

    appr_p = subparsers.add_parser("approve")
    appr_p.add_argument("id", type=str)
    appr_p.add_argument("--confirm", action="store_true")

    exec_p = subparsers.add_parser("execute")
    exec_p.add_argument("id", type=str)
    exec_p.add_argument("--token", type=str, required=True)

    try:
        opts = parser.parse_args(args)
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else 1

    if repo is None or config is None:
        sys.stderr.write("Action repository or configuration not available.\n")
        return 1

    if opts.subcommand == "list":
        proposals = repo.list_proposals(limit=opts.limit)
        if opts.json:
            sys.stdout.write(json.dumps([p.as_payload() for p in proposals], indent=2) + "\n")
            return 0
        if not proposals:
            sys.stdout.write("No action proposals found.\n")
            return 0
        sys.stdout.write(f"{'PROPOSAL ID':<20} {'ACTION TYPE':<24} {'RISK TIER':<16} {'CREATED AT':<27}\n")
        sys.stdout.write("-" * 90 + "\n")
        for p in proposals:
            sys.stdout.write(f"{p.proposal_id:<20} {p.action_type.value:<24} {p.risk_tier.value:<16} {p.created_at_utc:<27}\n")
        return 0

    elif opts.subcommand == "show":
        proposal = repo.get_proposal(opts.id)
        if proposal is None:
            sys.stderr.write(f"Error: Action proposal '{opts.id}' not found.\n")
            return 1

        audit_entries = repo.get_audit_entries(proposal_id=opts.id)
        mismatch_seq = verify_audit_chain(audit_entries)

        if opts.json:
            sys.stdout.write(
                json.dumps(
                    {
                        "proposal": proposal.as_payload(),
                        "audit_trail": [
                            {
                                "sequence": e.sequence,
                                "recorded_at_utc": e.recorded_at_utc,
                                "entry_kind": e.entry_kind,
                                "decision": e.decision,
                                "reason": e.reason,
                                "entry_hash": e.entry_hash,
                            }
                            for e in audit_entries
                        ],
                        "audit_chain_verified": mismatch_seq is None,
                    },
                    indent=2,
                )
                + "\n"
            )
            return 0

        sys.stdout.write(f"Proposal ID:   {proposal.proposal_id}\n")
        sys.stdout.write(f"Action Type:   {proposal.action_type.value}\n")
        sys.stdout.write(f"Risk Tier:     {proposal.risk_tier.value}\n")
        sys.stdout.write(f"Actor:         {proposal.actor}\n")
        sys.stdout.write(f"Created:       {proposal.created_at_utc}\n")
        sys.stdout.write(f"Audit Chain:   {'VERIFIED INTACT' if mismatch_seq is None else f'TAMPERED AT SEQ {mismatch_seq}'}\n")
        return 0

    elif opts.subcommand == "approve":
        if not opts.confirm:
            sys.stderr.write("Error: Local confirmation flag '--confirm' is required to approve actions.\n")
            return 1

        proposal = repo.get_proposal(opts.id)
        if proposal is None:
            sys.stderr.write(f"Error: Action proposal '{opts.id}' not found.\n")
            return 1

        clock = SystemClock()
        now_utc = clock.now_utc()
        approval = issue_approval(
            proposal,
            approver_identity="local_cli_operator",
            ttl_seconds=config.actions.approval_ttl_seconds,
            now_utc=now_utc,
        )
        repo.insert_approval(approval)

        sys.stdout.write(f"Approved proposal '{opts.id}'.\n")
        sys.stdout.write(f"Approval Token: {approval.token}\n")
        sys.stdout.write(f"Expires At:     {approval.expires_at_utc}\n")
        return 0

    elif opts.subcommand == "execute":
        proposal = repo.get_proposal(opts.id)
        if proposal is None:
            sys.stderr.write(f"Error: Action proposal '{opts.id}' not found.\n")
            return 1

        stored_approval: Approval | None = repo.get_approval_by_token(opts.token)
        clock = SystemClock()
        executor = ActionExecutor(config=config.actions)

        from cortex_v1.api.action_handlers import DefaultLiveState
        outcome = executor.execute_action(
            proposal=proposal,
            approval=stored_approval,
            provided_token=opts.token,
            live_state=DefaultLiveState(),
            now_utc=clock.now_utc(),
        )


        if not outcome.success:
            sys.stderr.write(f"Execution failed: {outcome.detail}\n")
            return 1

        sys.stdout.write(f"Execution succeeded: {outcome.detail}\n")
        return 0

    return 0
