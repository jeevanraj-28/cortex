"""Claim validator, evidence grounding, and causal-upgrade gate (§F.6, §F.7, §H).

TRUST: Model claims are untrusted; unreferenced claims are deleted, language violations
are dropped, and causal claims are capped by the deterministic gate.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from cortex_v1.presentation.epistemics import PolicyContext
from cortex_v1.reasoning.contracts import (
    ClaimLevel,
    EvidencePackage,
    EvidenceState,
    GapKind,
    ReasoningClaim,
    ReasoningIntegrity,
)
from cortex_v1.reasoning.parser import (
    ParsedResponse,
)

__all__ = [
    "FORBIDDEN_LANGUAGE_PATTERNS",
    "GroundedResponse",
    "check_language_violations",
    "validate_claims",
]

_CONFIDENCE_ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3}

# §H.1 Forbidden language phrases (case-insensitive substrings)
FORBIDDEN_LANGUAGE_PATTERNS: tuple[str, ...] = (
    # Causal
    "caused",
    "causing",
    "because",
    "due to",
    "root cause",
    "responsible for",
    "led to",
    "resulted in",
    "triggered by",
    "the reason is",
    # Security
    "malware",
    "malicious",
    "virus",
    "trojan",
    "attack",
    "attacker",
    "hacker",
    "intrusion",
    "breach",
    "exfiltrat",
    "suspicious activity",
    # Certainty
    "definitely",
    "certainly",
    "proves",
    "proven",
    "guaranteed",
    "obviously",
    "clearly indicates",
    "without doubt",
    "must be",
    # Medical
    "diagnosis",
    "diagnosed",
    "symptom of",
    "healthy",
    "unhealthy",
    # Remedial
    "we recommend",
    "you should",
    "will fix",
    "fixes",
    "will resolve",
    "resolve this",
    "safe to delete",
    "kill it",
    "just restart",
    "optimal",
    "best practice",
    "guaranteed to fix",
)

_PERCENT_PATTERN = re.compile(r"\d+%")


def _min_conf(c1: str, c2: str) -> str:
    """Return the lower of two ordinal confidence strings."""
    return c1 if _CONFIDENCE_ORDER.get(c1, 0) <= _CONFIDENCE_ORDER.get(c2, 0) else c2


def check_language_violations(text: str) -> bool:
    """Return True if text contains any forbidden §H.1 phrase or percentage pattern."""
    text_lower = text.lower()
    for pattern in FORBIDDEN_LANGUAGE_PATTERNS:
        if pattern in text_lower:
            return True
    if _PERCENT_PATTERN.search(text):
        return True
    return False


@dataclass(frozen=True, slots=True)
class GroundedResponse:
    """The outcome of the four-layer grounding and policy-capping pipeline."""

    evidence_state: EvidenceState
    claims: tuple[ReasoningClaim, ...]
    conclusion: ReasoningClaim | None
    missing_evidence: tuple[str, ...]
    recommended_investigations: tuple[str, ...]
    integrity: ReasoningIntegrity


def validate_claims(
    parsed: ParsedResponse,
    *,
    package: EvidencePackage,
    policy_context: PolicyContext | None = None,
) -> GroundedResponse:
    """Ground model claims against package evidence in strict fixed order (§F.6, §F.7, §H).

    Execution order:
      1. Drop unknown evidence IDs (counting each).
      2. Drop claims with zero surviving references.
      3. Downgrade conclusion with zero references to hypothesis.
      4. Apply §F.7 five-precondition causal gate to surviving conclusion.
      5. Apply policy capping (min with deterministic ceiling).
      6. Run §H language discipline lint over all model-authored strings.
    """
    dropped_unknown_ids = 0
    dropped_no_refs = 0
    dropped_language = 0
    downgraded_no_ref = 0
    downgraded_causal = 0
    downgraded_by_policy = 0
    cap_ids: list[str] = []

    package_item_ids = {e.evidence_id for e in package.index}
    package_item_map = {item.evidence_id: item for item in package.items}
    for item in package.contrary_items:
        package_item_map[item.evidence_id] = item

    # Helper for Step 1: filter valid evidence IDs
    def _filter_evidence_ids(raw_ids: Sequence[str]) -> tuple[str, ...]:
        nonlocal dropped_unknown_ids
        surviving: list[str] = []
        for ev_id in raw_ids:
            if ev_id in package_item_ids:
                surviving.append(ev_id)
            else:
                dropped_unknown_ids += 1
        return tuple(surviving)

    # -----------------------------------------------------------------------
    # Step 1 & 2: Filter claims and drop empty ones
    # -----------------------------------------------------------------------
    intermediate_claims: list[tuple[ClaimLevel, str, str, tuple[str, ...]]] = []

    # Process observed facts
    for fact in parsed.observed_facts:
        surviving = _filter_evidence_ids(fact.evidence_ids)
        if len(surviving) == 0:
            dropped_no_refs += 1
        else:
            intermediate_claims.append((ClaimLevel.OBSERVED, "low", fact.statement, surviving))

    # Process correlations
    for corr in parsed.correlations:
        surviving = _filter_evidence_ids(corr.evidence_ids)
        if len(surviving) == 0:
            dropped_no_refs += 1
        else:
            intermediate_claims.append((ClaimLevel.CORRELATED, corr.confidence, corr.statement, surviving))

    # Process hypotheses
    for hyp in parsed.hypotheses:
        surviving = _filter_evidence_ids(hyp.evidence_ids)
        if len(surviving) == 0:
            dropped_no_refs += 1
        else:
            intermediate_claims.append((ClaimLevel.HYPOTHESIS, hyp.confidence, hyp.statement, surviving))

    # -----------------------------------------------------------------------
    # Step 3 & 4: Process Conclusion
    # -----------------------------------------------------------------------
    conclusion_claim: tuple[ClaimLevel, str, str, tuple[str, ...]] | None = None

    if parsed.conclusion is not None:
        surviving_conc = _filter_evidence_ids(parsed.conclusion.evidence_ids)
        statement = parsed.conclusion.statement
        conf = parsed.conclusion.confidence

        if len(surviving_conc) == 0:
            # Step 3: Zero-reference downgrade
            downgraded_no_ref += 1
            if "CAP_NO_REFERENCE" not in cap_ids:
                cap_ids.append("CAP_NO_REFERENCE")
            fallback_ids = (package.items[0].evidence_id,) if package.items else ()
            if fallback_ids:
                conclusion_claim = (
                    ClaimLevel.HYPOTHESIS,
                    _min_conf(conf, "low"),
                    statement,
                    fallback_ids,
                )
            else:
                conclusion_claim = None

        else:
            # Step 4: §F.7 Causal-Upgrade Gate — 5 Preconditions
            # (a) Multiple evidence kinds (>= 2)
            cited_kinds = {
                package_item_map[ev_id].kind
                for ev_id in surviving_conc
                if ev_id in package_item_map
            }
            gate_a_ok = len(cited_kinds) >= 2

            # (b) Strong correlation (score >= 10)
            gate_b_ok = package.quality.max_correlation_score >= 10

            # (c) Recurrence (seen >= 3)
            gate_c_ok = (
                package.quality.recurrence_seen_count is not None
                and package.quality.recurrence_seen_count >= 3
            )

            # (d) All cited references resolve (resolution_ok == True)
            gate_d_ok = all(
                package_item_map[ev_id].resolution_ok
                for ev_id in surviving_conc
                if ev_id in package_item_map
            )

            # (e) No capability unavailable/not-supported gaps
            gate_e_ok = not any(
                g.gap_kind in (GapKind.CAPABILITY_UNAVAILABLE, GapKind.CAPABILITY_NOT_SUPPORTED)
                for g in package.gaps
            )

            failing_caps: list[str] = []
            if not gate_a_ok:
                failing_caps.append("CAP_CAUSAL_UNSUPPORTED")
            if not gate_b_ok:
                failing_caps.append("CAP_CAUSAL_WEAK_CORRELATION")
            if not gate_c_ok:
                failing_caps.append("CAP_CAUSAL_NOT_RECURRENT")
            if not gate_d_ok:
                failing_caps.append("CAP_CAUSAL_UNRESOLVED_REFERENCE")
            if not gate_e_ok:
                failing_caps.append("CAP_CAUSAL_CAPABILITY_GAP")

            if failing_caps:
                downgraded_causal += 1
                for c_id in failing_caps:
                    if c_id not in cap_ids:
                        cap_ids.append(c_id)
                conclusion_claim = (
                    ClaimLevel.HYPOTHESIS,
                    _min_conf(conf, "low"),
                    statement,
                    surviving_conc,
                )
            else:
                conclusion_claim = (
                    ClaimLevel.CONCLUSION,
                    conf,
                    statement,
                    surviving_conc,
                )

    # -----------------------------------------------------------------------
    # Step 5: Policy Capping (min with deterministic ceiling)
    # -----------------------------------------------------------------------
    policy_capped_claims: list[tuple[ClaimLevel, str, str, tuple[str, ...]]] = []
    for level, conf, stmt, ev_ids in intermediate_claims:
        target_level = level
        target_conf = conf

        # Deterministic ceiling
        if policy_context is not None:
            if policy_context.evidence_kinds_count <= 1 and target_level > ClaimLevel.OBSERVED:
                target_level = ClaimLevel.OBSERVED
                if "CAP_SINGLE_SOURCE" not in cap_ids:
                    cap_ids.append("CAP_SINGLE_SOURCE")
                downgraded_by_policy += 1

            if policy_context.has_unavailable_capability:
                if _CONFIDENCE_ORDER.get(target_conf, 0) > _CONFIDENCE_ORDER["low"]:
                    target_conf = "low"
                    if "CAP_CAPABILITY" not in cap_ids:
                        cap_ids.append("CAP_CAPABILITY")
                    downgraded_by_policy += 1

            if policy_context.is_coverage_partial_or_clamped:
                if _CONFIDENCE_ORDER.get(target_conf, 0) > _CONFIDENCE_ORDER["medium"]:
                    target_conf = "medium"
                    if "CAP_COVERAGE" not in cap_ids:
                        cap_ids.append("CAP_COVERAGE")
                    downgraded_by_policy += 1

        policy_capped_claims.append((target_level, target_conf, stmt, ev_ids))

    # -----------------------------------------------------------------------
    # Step 6: §H Language Discipline Lint
    # -----------------------------------------------------------------------
    final_claims: list[ReasoningClaim] = []
    for level, conf, stmt, ev_ids in policy_capped_claims:
        if check_language_violations(stmt):
            dropped_language += 1
            continue
        final_claims.append(
            ReasoningClaim(
                level=level,
                confidence=conf,
                statement=stmt,
                evidence_ids=ev_ids,
            )
        )

    final_conclusion: ReasoningClaim | None = None
    if conclusion_claim is not None:
        conc_level, conc_conf, conc_stmt, conc_ev_ids = conclusion_claim
        if check_language_violations(conc_stmt):
            dropped_language += 1
        elif conc_ev_ids:  # ReasoningClaim requires len(evidence_ids) >= 1
            final_conclusion = ReasoningClaim(
                level=conc_level,
                confidence=conc_conf,
                statement=conc_stmt,
                evidence_ids=conc_ev_ids,
            )

    # Package gap IDs and ceiling on evidence state
    real_gaps = [g for g in package.gaps if g.gap_kind != GapKind.NO_CONTRARY_EVIDENCE_FOUND]
    if len(real_gaps) >= 2:
        package_state_ceiling = EvidenceState.INSUFFICIENT
    elif len(real_gaps) == 1:
        package_state_ceiling = EvidenceState.PARTIAL
    else:
        package_state_ceiling = EvidenceState.SUFFICIENT

    state_order = {
        EvidenceState.INSUFFICIENT: 0,
        EvidenceState.PARTIAL: 1,
        EvidenceState.SUFFICIENT: 2,
    }

    if len(final_claims) == 0 and final_conclusion is None:
        evidence_state = EvidenceState.INSUFFICIENT
    else:
        # Downgrade-only: model cannot claim higher state than package allows
        model_state = parsed.evidence_state
        if state_order.get(model_state, 0) <= state_order.get(package_state_ceiling, 0):
            evidence_state = model_state
        else:
            evidence_state = package_state_ceiling

    # Ensure all package gaps are rendered in missing_evidence
    package_gap_ids = [g.gap_id for g in package.gaps]
    missing_evidence_list: list[str] = list(package_gap_ids)
    for me in parsed.missing_evidence:
        if me not in missing_evidence_list:
            missing_evidence_list.append(me)

    integrity = ReasoningIntegrity(
        dropped_unknown_evidence_id=dropped_unknown_ids,
        dropped_no_surviving_reference=dropped_no_refs,
        dropped_language_violation=dropped_language,
        downgraded_no_reference=downgraded_no_ref,
        downgraded_causal_unsupported=downgraded_causal,
        downgraded_by_policy=downgraded_by_policy,
        truncated_strings=0,
        retry_used=False,
        cap_ids=tuple(cap_ids),
    )

    return GroundedResponse(
        evidence_state=evidence_state,
        claims=tuple(final_claims),
        conclusion=final_conclusion,
        missing_evidence=tuple(missing_evidence_list),
        recommended_investigations=parsed.recommended_investigations,
        integrity=integrity,
    )

