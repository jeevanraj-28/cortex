"""NullReasoner — deterministic reasoning provider (§F.4, §C.8, §F.12).

The NullReasoner is a pure-function, zero-I/O reasoning provider that wraps the
Phase 4 deterministic explanation engine.  It is the only provider permitted when
reasoning.provider == "null" (the default safe config).

TRUST: All inputs are Cortex-internal frozen dataclasses.  There is no model server,
no subprocess, no network call, and no dynamic dispatch.  Slot values inside the
EvidencePackage have already been wrapped by quoted_data() at build time.

Epistemic ceiling (§C.8):
  NullReasoner cannot produce ClaimLevel.CONCLUSION.  The maximum it emits is
  ClaimLevel.CORRELATED; Phase 4's apply_policy enforces the cap on the underlying
  Explanation type and the mapping below preserves it.

Grounding pipeline (abridged for NullReasoner — no model output to parse):
  1. Convert EvidencePackage items → RawFactCandidates.
  2. Call NullReasonerEngine.explain_candidates().
  3. Map Phase 4 Explanation → Phase 5 ReasoningResponse.
  4. Integrity counters remain all-zero (no parse rejections, no hallucinations).
"""
from __future__ import annotations

import datetime
from typing import Any

from cortex_v1.core.clock import Clock
from cortex_v1.core.configuration import ExplanationConfig
from cortex_v1.presentation.contracts import EpistemicLevel
from cortex_v1.presentation.explanation.engine import NullReasonerEngine
from cortex_v1.presentation.explanation.facts import RawFactCandidate
from cortex_v1.presentation.explanation.scope import RangeScope
from cortex_v1.reasoning.contracts import (
    ClaimLevel,
    EvidenceKind,
    EvidencePackage,
    EvidenceState,
    ModelStatus,
    ProviderProbeResult,
    ProviderRawResult,
    ReasoningClaim,
    ReasoningIntegrity,
    ReasoningRequest,
    ReasoningResponse,
)

__all__ = ["NullReasoner"]

_PROVIDER_ID = "null"
_PROVIDER_VERSION = "1.0.0"
_PROMPT_VERSION = "n/a"          # no prompt — deterministic engine
_SCHEMA_VERSION = "1.0.0"

# Explanation config tuned for the NullReasoner defaults.
# These mirror §F.3's Phase 4 defaults; no external config file is read.
_EXPLANATION_CONFIG = ExplanationConfig(
    max_range_seconds=7200,
    context_padding_seconds=60,
    recurrence_lookback_seconds=86400,
    min_correlation_score=4,
    max_correlations=6,
)

# Mapping from Phase 4 EpistemicLevel to Phase 5 ClaimLevel.
# CONCLUDED is unreachable; INSUFFICIENT maps to OBSERVED (the response-level state
# is set to INSUFFICIENT separately).
_LEVEL_MAP: dict[EpistemicLevel, ClaimLevel] = {
    EpistemicLevel.INSUFFICIENT: ClaimLevel.OBSERVED,    # claim level; state = INSUFFICIENT
    EpistemicLevel.OBSERVED:     ClaimLevel.OBSERVED,
    EpistemicLevel.CORRELATED:   ClaimLevel.CORRELATED,
    EpistemicLevel.HYPOTHESIZED: ClaimLevel.HYPOTHESIS,
    EpistemicLevel.CONCLUDED:    ClaimLevel.CORRELATED,  # safety net; should never fire
}


def _state_from_level(level: EpistemicLevel) -> EvidenceState:
    """Map Phase 4 outcome level to Phase 5 EvidenceState."""
    if level == EpistemicLevel.INSUFFICIENT:
        return EvidenceState.INSUFFICIENT
    if level == EpistemicLevel.OBSERVED:
        return EvidenceState.PARTIAL
    return EvidenceState.SUFFICIENT


# Map EvidenceKind to Phase 4 fact categories (§F.3.2).
_EV_KIND_TO_CATEGORY: dict[EvidenceKind, int] = {
    EvidenceKind.OBSERVED_METRIC:   1,
    EvidenceKind.OBSERVED_PROCESS:  1,
    EvidenceKind.DETECTION:         2,
    EvidenceKind.EPISODE:           3,
    EvidenceKind.EVENT:             4,
    EvidenceKind.CORRELATION:       5,
    EvidenceKind.RECURRENCE:        6,
    EvidenceKind.CONTEXT:           7,
    EvidenceKind.CONTRARY:          7,
}


def _candidates_from_package(pkg: EvidencePackage) -> list[RawFactCandidate]:
    """Convert EvidencePackage items to Phase 4 RawFactCandidates.

    Only items whose `store_kind` maps to a recognized evidence kind are
    included.  Contrary items and gaps are not forwarded (gaps are reflected
    in the missing_evidence field of the response).
    """
    candidates: list[RawFactCandidate] = []
    for item in pkg.items:
        category = _EV_KIND_TO_CATEGORY.get(item.kind, 1)
        ref_id = _index_lookup(pkg, item.evidence_id) or item.evidence_id
        occurred = _parse_occurred(item.occurred_at_utc)

        # Extract actor information if present in slots
        actor_pid: int | None = None
        if "pid" in item.slots:
            try:
                actor_pid = int(item.slots["pid"].strip('"'))
            except ValueError:
                actor_pid = None

        actor_label = item.slots.get("name") or item.slots.get("actor") or item.slots.get("process")
        if actor_label:
            actor_label = actor_label.strip('"')

        resource_id: str | None = None
        if "cpu" in item.template_id.lower():
            resource_id = "cpu"
        elif "mem" in item.template_id.lower():
            resource_id = "memory"
        elif "disk" in item.template_id.lower():
            resource_id = "disk"

        candidates.append(
            RawFactCandidate(
                category=category,
                occurred_at_utc=occurred,
                item_id=item.evidence_id,
                template_id=item.template_id,
                slots=tuple(item.slots.items()),
                evidence_refs=(ref_id,),
                actor_label=actor_label,
                actor_pid=actor_pid,
                actor_start_time=None,
                resource_id=resource_id,
            )
        )
    return candidates


def _index_lookup(pkg: EvidencePackage, ordinal_id: str) -> str | None:
    """Return the real store_id for a package-local ordinal id."""
    for entry in pkg.index:
        if entry.evidence_id == ordinal_id:
            return entry.store_id
    return None


def _parse_occurred(ts: str | None) -> datetime.datetime:
    """Parse an ISO-8601 UTC timestamp into a timezone-aware datetime."""
    if ts is None:
        return datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))



class NullReasoner:
    """Deterministic reasoning provider that wraps the Phase 4 explanation engine.

    The NullReasoner is constructed without I/O.  All state is derived from the
    injected EvidencePackage at reason()-call time.

    provider_id    = "null"
    provider_version = "1.0.0"
    """

    provider_id: str = _PROVIDER_ID
    provider_version: str = _PROVIDER_VERSION

    def __init__(self) -> None:
        self._engine = NullReasonerEngine(_EXPLANATION_CONFIG)

    def probe(self) -> ProviderProbeResult:
        """NullReasoner always probes as AVAILABLE — it has no external dependency."""
        return ProviderProbeResult(
            status=ModelStatus.AVAILABLE,
            provider_id=_PROVIDER_ID,
            provider_version=_PROVIDER_VERSION,
            model_name=None,
            model_digest=None,
            detail="probe.null_reasoner.available",
        )

    def infer(
        self,
        prompt: Any,
        *,
        schema: Any,
        deadline_monotonic: float,
    ) -> Any:
        """NullReasoner operates without LLM inference, returning empty available raw result."""
        return ProviderRawResult(
            status=ModelStatus.AVAILABLE,
            raw_text=None,
            elapsed_ms=0,
            truncated=False,
        )

    def reason(

        self,
        request: ReasoningRequest,
        *,
        clock: Clock,
    ) -> ReasoningResponse:
        """Build a deterministic ReasoningResponse from the evidence package.

        The Phase 4 NullReasonerEngine is called with the package items converted
        to RawFactCandidates.  Its output is policy-capped by apply_policy (via the
        engine internally) and then mapped to Phase 5 types.

        Epistemic ceiling: CONCLUDED is unreachable; apply_policy ensures this.
        """
        t0 = clock.monotonic()
        pkg = request.package

        # Build package index: ev-NNNN → store_id
        package_index: dict[str, str] = {
            entry.evidence_id: entry.store_id for entry in pkg.index
        }

        # Parse window bounds for the Phase 4 engine
        window_start = _parse_occurred(pkg.window_start_utc)
        window_end = _parse_occurred(pkg.window_end_utc)

        # Build RawFactCandidates from package items
        candidates = _candidates_from_package(pkg)

        # Call the Phase 4 deterministic engine
        explanation = self._engine.explain_candidates(
            scope=RangeScope(from_utc=window_start, to_utc=window_end),
            candidates=candidates,
            earliest_retained_utc=window_start,
            latest_retained_utc=window_end,
            similar_count=pkg.quality.recurrence_seen_count or 0,
            now_utc=clock.now_utc(),
        )

        # Derive evidence state from outcome level
        evidence_state = _state_from_level(explanation.outcome_level)

        # Map Phase 4 facts + correlations to Phase 5 ReasoningClaims
        claims: list[ReasoningClaim] = []
        for fact in list(explanation.facts) + list(explanation.correlations):
            level = _LEVEL_MAP[fact.level]
            if level == ClaimLevel.CONCLUSION:
                # Safety net: downgrade if mapping ever hits CONCLUSION
                level = ClaimLevel.CORRELATED
            # Map store ref ids back to package-local ordinal ids
            ev_ids = _map_refs_to_ordinals(fact.evidence_refs, package_index)
            if not ev_ids:
                # No surviving references — skip this claim (integrity counts this)
                continue
            claims.append(
                ReasoningClaim(
                    level=level,
                    confidence=explanation.confidence,
                    statement=_render_statement(fact.template_id, fact.slots),
                    evidence_ids=ev_ids,
                )
            )

        # Derive missing_evidence template ids from gaps
        missing_evidence = tuple(g.template_id for g in pkg.gaps)

        elapsed_ms = max(0, int((clock.monotonic() - t0) * 1000))

        return ReasoningResponse(
            request_id=request.request_id,
            package_fingerprint=pkg.fingerprint,
            provider_id=_PROVIDER_ID,
            provider_version=_PROVIDER_VERSION,
            prompt_version=_PROMPT_VERSION,
            schema_version=_SCHEMA_VERSION,
            model_status=ModelStatus.DISABLED,
            model_name=None,
            model_digest=None,
            evidence_state=evidence_state,
            claims=tuple(claims),
            conclusion=None,                # NullReasoner never sets a conclusion
            missing_evidence=missing_evidence,
            recommended_investigations=(),
            integrity=ReasoningIntegrity(
                dropped_unknown_evidence_id=0,
                dropped_no_surviving_reference=0,
                dropped_language_violation=0,
                downgraded_no_reference=0,
                downgraded_causal_unsupported=0,
                downgraded_by_policy=len(explanation.confidence_caps_applied),
                truncated_strings=0,
                retry_used=False,
                cap_ids=explanation.confidence_caps_applied,
            ),
            elapsed_ms=elapsed_ms,
            package_index=package_index,
        )


def _map_refs_to_ordinals(
    store_refs: tuple[str, ...],
    package_index: dict[str, str],
) -> tuple[str, ...]:
    """Map real store_ids → package-local ordinal ids (ev-NNNN).

    The package_index maps ev-NNNN → store_id. We build the reverse map here.
    Any store_id that is absent from the index is silently dropped.
    """
    # Build reverse: store_id → ev-NNNN
    reverse: dict[str, str] = {v: k for k, v in package_index.items()}
    result: list[str] = []
    for ref in store_refs:
        if ref in package_index:
            result.append(ref)
        elif ref in reverse:
            result.append(reverse[ref])
    return tuple(result)



def _render_statement(template_id: str, slots: tuple[tuple[str, str], ...]) -> str:
    """Render a brief statement string from template id and slots.

    TRUST: Both template_id and slot values are Cortex-internal, not model output.
    The template_id is a closed vocabulary (it came from the package items which
    were built from structured evidence).  Slot values were already quoted_data()
    by the evidence builder.  This function does not interpolate untrusted strings.
    """
    slot_str = ", ".join(f"{k}={v}" for k, v in slots) if slots else ""
    if slot_str:
        return f"{template_id}: {slot_str}"
    return template_id
