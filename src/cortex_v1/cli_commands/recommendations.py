"""Phase 5 CLI ``cortex recommendations`` command (§F.10, §F.14, P5.12).

Accepts:
- ``cortex recommendations list [--risk-tier <tier>] [--fresh-only] [--json]``
- ``cortex recommendations show <recommendation_row_id> [--json]``
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import UTC, datetime

import click

from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.repositories.recommendation_repository import (
    RecommendationRepository,
)
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.presentation.templates import render_template
from cortex_v1.recommendations.contracts import RiskTier

__all__ = ["recommendations_cmd"]

_TIER_GLYPHS = {
    RiskTier.INVESTIGATE.value: "●",
    RiskTier.SAFE_DIAGNOSTIC.value: "◈",
}


def _get_connection(ctx: click.Context) -> sqlite3.Connection | None:
    """Acquire a sqlite3 connection from click context."""
    db_path = ctx.obj.get("db") if isinstance(ctx.obj, dict) else None
    if db_path:
        try:
            return sqlite3.connect(db_path)
        except Exception:
            return None
    return None



@click.group(name="recommendations")
def recommendations_cmd() -> None:
    """Query, inspect, and trace closed deterministic recommendations (§F.10)."""


@recommendations_cmd.command(name="list")
@click.option(
    "--risk-tier",
    type=click.Choice(["investigate", "safe_diagnostic"], case_sensitive=False),
    default=None,
    help="Filter by risk tier.",
)
@click.option(
    "--fresh-only",
    is_flag=True,
    default=False,
    help="Exclude recommendations whose supporting evidence has expired.",
)
@click.option(
    "--limit",
    type=int,
    default=50,
    help="Maximum recommendations to return (default 50, max 200).",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Output machine-readable JSON.",
)
@click.pass_context
def list_subcmd(
    ctx: click.Context,
    risk_tier: str | None,
    fresh_only: bool,
    limit: int,
    as_json: bool,
) -> None:
    """List stored recommendations."""
    conn = _get_connection(ctx)
    if conn is None:
        click.echo("Error: Unable to connect to storage database.", err=True)
        sys.exit(3)

    now_utc = datetime.now(tz=UTC)
    now_str = format_utc(now_utc)
    repo = RecommendationRepository(conn)
    records, next_cursor = repo.list_recommendations(
        risk_tier=risk_tier,
        fresh_only=fresh_only,
        now_utc_str=now_str if fresh_only else None,
        limit=limit,
    )

    if as_json:
        payload = {
            "items": [
                {
                    "recommendation_row_id": r.recommendation_row_id,
                    "recommendation_id": r.recommendation_id,
                    "request_id": r.request_id,
                    "created_at_utc": r.created_at_utc,
                    "risk_tier": r.risk_tier,
                    "reversibility": r.reversibility,
                    "template_id": r.template_id,
                    "slots": r.slots,
                    "evidence_ids": list(r.evidence_ids),
                    "confidence_band": r.confidence_band,
                    "stale_after_utc": r.stale_after_utc,
                    "is_stale": now_str > r.stale_after_utc,
                }
                for r in records
            ],
            "next_cursor": next_cursor,
        }
        click.echo(canonical_json(payload))
        return

    if not records:
        click.echo("No recommendations found.")
        return

    click.echo(f"RECOMMENDATIONS ({len(records)} found)")
    click.echo("-" * 80)
    for r in records:
        is_stale = now_str > r.stale_after_utc
        stale_tag = " [STALE]" if is_stale else ""
        glyph = _TIER_GLYPHS.get(r.risk_tier, "○")
        try:
            headline = render_template(r.template_id, r.slots)
        except Exception:
            headline = r.template_id

        click.echo(f"{glyph} {r.recommendation_row_id} | {r.risk_tier.upper()}{stale_tag} | band: {r.confidence_band}")
        click.echo(f"  {headline}")
        click.echo(f"  Cited Evidence: {', '.join(r.evidence_ids)}")
        click.echo("")


@recommendations_cmd.command(name="show")
@click.argument("recommendation_row_id", type=str)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Output machine-readable JSON.",
)
@click.pass_context
def show_subcmd(
    ctx: click.Context,
    recommendation_row_id: str,
    as_json: bool,
) -> None:
    """Show details for a single recommendation."""
    conn = _get_connection(ctx)
    if conn is None:
        click.echo("Error: Unable to connect to storage database.", err=True)
        sys.exit(3)

    repo = RecommendationRepository(conn)
    rec = repo.get_recommendation(recommendation_row_id)
    if rec is None:
        click.echo(f"Error: Recommendation '{recommendation_row_id}' not found.", err=True)
        sys.exit(4)

    now_utc = datetime.now(tz=UTC)
    now_str = format_utc(now_utc)
    is_stale = now_str > rec.stale_after_utc

    if as_json:
        payload = {
            "recommendation_row_id": rec.recommendation_row_id,
            "recommendation_id": rec.recommendation_id,
            "request_id": rec.request_id,
            "created_at_utc": rec.created_at_utc,
            "package_fingerprint": rec.package_fingerprint,
            "risk_tier": rec.risk_tier,
            "reversibility": rec.reversibility,
            "template_id": rec.template_id,
            "slots": rec.slots,
            "evidence_ids": list(rec.evidence_ids),
            "confidence_band": rec.confidence_band,
            "stale_after_utc": rec.stale_after_utc,
            "is_stale": is_stale,
        }
        click.echo(canonical_json(payload))
        return

    glyph = _TIER_GLYPHS.get(rec.risk_tier, "○")
    stale_tag = " [STALE]" if is_stale else ""
    try:
        headline = render_template(rec.template_id, rec.slots)
    except Exception:
        headline = rec.template_id

    click.echo("RECOMMENDATION DETAIL")
    click.echo("=" * 60)
    click.echo(f"Row ID:          {rec.recommendation_row_id}")
    click.echo(f"Catalog ID:      {rec.recommendation_id}")
    click.echo(f"Risk Tier:       {glyph} {rec.risk_tier.upper()}{stale_tag}")
    click.echo(f"Reversibility:   {rec.reversibility}")
    click.echo(f"Confidence Band: {rec.confidence_band}")
    click.echo(f"Created UTC:     {rec.created_at_utc}")
    click.echo(f"Stale After UTC: {rec.stale_after_utc}")
    click.echo(f"Headline:        {headline}")
    click.echo(f"Evidence IDs:    {', '.join(rec.evidence_ids)}")
    click.echo(f"Slots:           {json.dumps(rec.slots)}")
