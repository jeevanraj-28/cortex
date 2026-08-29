"""Phase 5 CLI ``cortex reason`` command (§F.14).

Accepts:
- ``cortex reason --question-kind <kind> --from <iso> --to <iso>``
- ``cortex reason --question-kind <kind> --last <duration>``

Supports `--json` and human rendering with degradation banner and integrity line.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta

import click

from cortex_v1.cli_commands.read_commands import (
    _EXIT_USAGE,
    _MAX_RANGE_SECONDS,
    _parse_duration,
    _parse_iso,
)
from cortex_v1.core.clock import SystemClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.reasoning.contracts import (
    ClaimLevel,
    EvidenceBundle,
    GapKind,
    QuestionKind,
    RawGapCandidate,
    ReasoningRequest,
    ReasoningResponse,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.providers.null import NullReasoner

__all__ = ["reason_cmd"]

_GLYPHS: dict[ClaimLevel, str] = {
    ClaimLevel.OBSERVED: "●",
    ClaimLevel.CORRELATED: "◈",
    ClaimLevel.HYPOTHESIS: "◇",
    ClaimLevel.CONCLUSION: "★",
}



def _render_human_reasoning(response: ReasoningResponse) -> str:
    lines: list[str] = []

    if response.provider_id == "null":
        lines.append("[DEGRADATION: Reasoning rendered by deterministic NullReasoner (no local model configured)]")
        lines.append("")

    lines.append("REASONING ASSESSMENT")
    lines.append(f"Evidence State: {response.evidence_state.value.upper()} · Model Status: {response.model_status.value}")
    lines.append("")

    # Claims
    if response.claims:
        lines.append("Claims:")
        for c in response.claims:
            glyph = _GLYPHS.get(c.level, "·")
            refs_str = " ".join(f"[{eid}]" for eid in c.evidence_ids) if c.evidence_ids else "[no-refs]"
            lines.append(f"  {glyph} [{c.level.value.upper()}] ({c.confidence}) {c.statement} {refs_str}")
        lines.append("")

    # Conclusion
    if response.conclusion:
        glyph = _GLYPHS.get(response.conclusion.level, "★")
        refs_str = " ".join(f"[{eid}]" for eid in response.conclusion.evidence_ids) if response.conclusion.evidence_ids else ""
        lines.append(f"Conclusion: {glyph} ({response.conclusion.confidence}) {response.conclusion.statement} {refs_str}")
        lines.append("")

    # Missing Evidence
    if response.missing_evidence:
        lines.append("Missing Evidence:")
        for m in response.missing_evidence:
            lines.append(f"  ○ {m}")
        lines.append("")


    # Integrity Summary Line
    integ = response.integrity
    total_drops = integ.dropped_unknown_evidence_id + integ.dropped_no_surviving_reference + integ.dropped_language_violation
    total_downgrades = integ.downgraded_no_reference + integ.downgraded_causal_unsupported + integ.downgraded_by_policy
    total_caps = len(integ.cap_ids)
    lines.append(
        f"Integrity: {total_drops} drops, {total_downgrades} downgrades, {total_caps} caps | "
        f"Provider: {response.provider_id} ({response.provider_version})"
    )

    return "\n".join(lines)


@click.command("reason")
@click.option(
    "--question-kind",
    "question_kind_str",
    type=str,
    required=True,
    help="Question kind (e.g. why_slow_now, what_changed, why_process_started, what_correlated_with).",
)
@click.option("--from", "from_iso", type=str, default=None, help="Start time in ISO-8601 UTC.")
@click.option("--to", "to_iso", type=str, default=None, help="End time in ISO-8601 UTC.")
@click.option("--last", "last_duration", type=str, default=None, help="Lookback duration (e.g. 15m, 1h).")
@click.option("--json", "as_json", is_flag=True, default=False, help="Output canonical JSON.")
@click.pass_context
def reason_cmd(
    ctx: click.Context,
    question_kind_str: str,
    from_iso: str | None,
    to_iso: str | None,
    last_duration: str | None,
    as_json: bool,
) -> None:
    """Perform structured reasoning over stored evidence (§F.14)."""
    # 1. Parse question_kind
    try:
        question_kind = QuestionKind(question_kind_str.lower().strip())
    except ValueError:
        click.echo(
            f"Error: invalid question-kind {question_kind_str!r}. "
            f"Allowed: {', '.join(k.value for k in QuestionKind)}",
            err=True,
        )
        sys.exit(_EXIT_USAGE)

    # 2. Parse time window
    now_utc = datetime.now(tz=UTC)
    if last_duration is not None:
        if from_iso or to_iso:
            click.echo("Error: cannot combine --last with --from or --to", err=True)
            sys.exit(_EXIT_USAGE)
        duration = _parse_duration(last_duration)
        if duration is None or duration.total_seconds() <= 0:
            click.echo(f"Error: invalid duration {last_duration!r}", err=True)
            sys.exit(_EXIT_USAGE)
        to_dt = now_utc
        from_dt = now_utc - duration

    elif from_iso or to_iso:
        if not (from_iso and to_iso):
            click.echo("Error: both --from and --to are required when specifying a range", err=True)
            sys.exit(_EXIT_USAGE)
        parsed_from = _parse_iso(from_iso)
        parsed_to = _parse_iso(to_iso)
        if not parsed_from or not parsed_to:
            click.echo("Error: invalid ISO timestamp in --from or --to", err=True)
            sys.exit(_EXIT_USAGE)
        from_dt = parsed_from
        to_dt = parsed_to
    else:
        # Default: last 15 minutes
        to_dt = now_utc
        from_dt = now_utc - timedelta(minutes=15)

    if (to_dt - from_dt).total_seconds() <= 0:
        click.echo("Error: --to timestamp cannot precede or equal --from timestamp", err=True)
        sys.exit(_EXIT_USAGE)

    if (to_dt - from_dt).total_seconds() > _MAX_RANGE_SECONDS:
        click.echo(f"Error: requested range exceeds maximum of {_MAX_RANGE_SECONDS}s", err=True)
        sys.exit(_EXIT_USAGE)

    # 3. Build Evidence Package
    bundle = EvidenceBundle(
        window_start_utc=format_utc(from_dt),
        window_end_utc=format_utc(to_dt),
        items=(),

        gaps=(
            RawGapCandidate(
                gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                subject="window",
                template_id="GAP_NONE",
                slots={},
            ),
        ),
    )
    clock = SystemClock()
    package = build_evidence_package(
        bundle,
        question_kind=question_kind,
        config=ReasoningConfig(),
        clock=clock,
        id_generator=SequentialIdGenerator(),
    )
    request = ReasoningRequest(
        request_id="cli-req",
        question_kind=question_kind,
        package=package,
    )

    # 4. Perform reasoning
    provider = NullReasoner()
    response = provider.reason(request, clock=clock)

    # 5. Output
    if as_json:
        claims_list = [
            {
                "level": c.level.value,
                "confidence": c.confidence,
                "statement": c.statement,
                "evidence_ids": list(c.evidence_ids),
            }
            for c in response.claims
        ]
        conclusion_data = None
        if response.conclusion:
            conclusion_data = {
                "level": response.conclusion.level.value,
                "confidence": response.conclusion.confidence,
                "statement": response.conclusion.statement,
                "evidence_ids": list(response.conclusion.evidence_ids),
            }
        out_dict = {
            "provider_id": response.provider_id,
            "provider_version": response.provider_version,
            "model_status": response.model_status.value,
            "evidence_state": response.evidence_state.value,
            "claims": claims_list,
            "conclusion": conclusion_data,
            "missing_evidence": list(response.missing_evidence),
            "recommended_investigations": list(response.recommended_investigations),

            "integrity": {
                "dropped_unknown_evidence_id": response.integrity.dropped_unknown_evidence_id,
                "dropped_no_surviving_reference": response.integrity.dropped_no_surviving_reference,
                "dropped_language_violation": response.integrity.dropped_language_violation,
                "downgraded_no_reference": response.integrity.downgraded_no_reference,
                "downgraded_causal_unsupported": response.integrity.downgraded_causal_unsupported,
                "downgraded_by_policy": response.integrity.downgraded_by_policy,
                "truncated_strings": response.integrity.truncated_strings,
                "retry_used": response.integrity.retry_used,
                "cap_ids": list(response.integrity.cap_ids),
            },
        }
        click.echo(canonical_json(out_dict))
    else:
        click.echo(_render_human_reasoning(response))
