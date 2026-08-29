"""Strict response parser and retry loop (§F.5, §F.6).

TRUST: Input bytes are untrusted; output is strictly validated frozen objects or typed rejections.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any

from cortex_v1.reasoning.contracts import (
    EvidencePackage,
    EvidenceState,
)

__all__ = [
    "ParsedConclusion",
    "ParsedCorrelation",
    "ParsedFact",
    "ParsedHypothesis",
    "ParsedResponse",
    "ParseOutcome",
    "ParseRejection",
    "ParseRejectionReason",
    "RETRY_FEEDBACK_TEMPLATE",
    "parse_response",
    "render_retry_feedback",
]

_MAX_INPUT_BYTES: int = 262144  # 256 KiB
_MAX_DEPTH: int = 6
_MAX_STATEMENT_CHARS: int = 600
_MAX_OTHER_STRING_CHARS: int = 200

_MAX_OBSERVED_FACTS: int = 12
_MAX_CORRELATIONS: int = 8
_MAX_HYPOTHESES: int = 5
_MAX_MISSING_EVIDENCE: int = 10
_MAX_RECOMMENDED_INVESTIGATIONS: int = 5
_MIN_EVIDENCE_IDS: int = 1
_MAX_EVIDENCE_IDS: int = 8

_ALLOWED_EVIDENCE_STATES = frozenset({"sufficient", "partial", "insufficient"})
_ALLOWED_CONFIDENCE = frozenset({"low", "medium", "high"})

RETRY_FEEDBACK_TEMPLATE: str = (
    "<<<CORTEX_RETRY_FEEDBACK>>>\n"
    "REJECTION_REASON: {reason}\n"
    "FIELD_PATH: {field_path}\n"
    "DETAIL: {detail}\n"
    "<<<CORTEX_END_RETRY_FEEDBACK>>>"
)


class ParseRejectionReason(str, Enum):
    """Enumeration of strict parser rejection reasons (§F.5.2)."""

    INPUT_TOO_LARGE = "input_too_large"
    NOT_BARE_JSON = "not_bare_json"
    INVALID_JSON = "invalid_json"
    NON_FINITE_NUMBER = "non_finite_number"
    FLOAT_NOT_ALLOWED = "float_not_allowed"
    DUPLICATE_KEY = "duplicate_key"
    TRAILING_CONTENT = "trailing_content"
    DEPTH_EXCEEDED = "depth_exceeded"
    UNKNOWN_KEY = "unknown_key"
    MISSING_REQUIRED_KEY = "missing_required_key"
    WRONG_TYPE = "wrong_type"
    ENUM_VIOLATION = "enum_violation"
    STRING_TOO_LONG = "string_too_long"
    ARRAY_TOO_LONG = "array_too_long"
    MISSING_EVIDENCE_IDS = "missing_evidence_ids"


@dataclass(frozen=True, slots=True)
class ParseRejection:
    """Typed rejection returned when model response fails strict validation."""

    reason: ParseRejectionReason
    detail: str
    field_path: str


@dataclass(frozen=True, slots=True)
class ParsedFact:
    statement: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ParsedCorrelation:
    statement: str
    evidence_ids: tuple[str, ...]
    confidence: str


@dataclass(frozen=True, slots=True)
class ParsedHypothesis:
    statement: str
    evidence_ids: tuple[str, ...]
    confidence: str
    discriminating_observation: str


@dataclass(frozen=True, slots=True)
class ParsedConclusion:
    statement: str
    evidence_ids: tuple[str, ...]
    confidence: str


@dataclass(frozen=True, slots=True)
class ParsedResponse:
    evidence_state: EvidenceState
    observed_facts: tuple[ParsedFact, ...]
    correlations: tuple[ParsedCorrelation, ...]
    hypotheses: tuple[ParsedHypothesis, ...]
    conclusion: ParsedConclusion | None
    missing_evidence: tuple[str, ...]
    recommended_investigations: tuple[str, ...]


ParseOutcome = ParsedResponse | ParseRejection


def render_retry_feedback(rejection: ParseRejection) -> str:
    """Render the machine reason code and field path for the single retry attempt (§F.5.3)."""
    return RETRY_FEEDBACK_TEMPLATE.format(
        reason=rejection.reason.value,
        field_path=rejection.field_path,
        detail=rejection.detail,
    )


class _CustomJsonException(Exception):
    def __init__(self, reason: ParseRejectionReason, detail: str, field_path: str = "$") -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.field_path = field_path


def _reject_non_finite(val: str) -> None:
    raise _CustomJsonException(
        ParseRejectionReason.NON_FINITE_NUMBER,
        f"Non-finite numeric literal {val!r} is not allowed.",
    )


def _reject_float(val: str) -> None:
    raise _CustomJsonException(
        ParseRejectionReason.FLOAT_NOT_ALLOWED,
        f"Float numeric literal {val!r} is not allowed. Confidence must be ordinal.",
    )


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise _CustomJsonException(
                ParseRejectionReason.DUPLICATE_KEY,
                f"Duplicate key {key!r} detected in JSON object.",
                field_path=key,
            )
        seen[key] = value
    return seen


def _measure_depth(val: Any, current_depth: int = 1) -> int:
    if current_depth > _MAX_DEPTH:
        return current_depth
    if isinstance(val, dict):
        if not val:
            return current_depth
        return max(_measure_depth(v, current_depth + 1) for v in val.values())
    if isinstance(val, list):
        if not val:
            return current_depth
        return max(_measure_depth(item, current_depth + 1) for item in val)
    return current_depth


def parse_response(
    raw: str,
    *,
    package: EvidencePackage | None = None,
) -> ParseOutcome:
    """Parse and strictly validate a raw model response string.

    Returns ParsedResponse on complete validation or ParseRejection on any schema failure.
    """
    if not isinstance(raw, str):
        return ParseRejection(
            reason=ParseRejectionReason.WRONG_TYPE,
            detail="Raw response must be a string.",
            field_path="$",
        )

    # 1. Bounded read / size check
    encoded_len = len(raw.encode("utf-8"))
    if encoded_len > _MAX_INPUT_BYTES:
        return ParseRejection(
            reason=ParseRejectionReason.INPUT_TOO_LARGE,
            detail=f"Response length ({encoded_len} bytes) exceeds limit of {_MAX_INPUT_BYTES} bytes.",
            field_path="$",
        )

    # 2. Empty / whitespace check
    stripped = raw.strip()
    if not stripped:
        return ParseRejection(
            reason=ParseRejectionReason.INVALID_JSON,
            detail="Response is empty or contains only whitespace.",
            field_path="$",
        )

    # 3. Markdown fences rejection
    if stripped.startswith("```") or stripped.endswith("```"):
        return ParseRejection(
            reason=ParseRejectionReason.NOT_BARE_JSON,
            detail="Response contains markdown code fences. Bare JSON is required.",
            field_path="$",
        )

    # 4. Strict JSON parsing with custom hooks
    decoder = json.JSONDecoder(
        parse_constant=_reject_non_finite,
        parse_float=_reject_float,
        object_pairs_hook=_reject_duplicate_keys,
    )

    try:
        parsed_obj, end_idx = decoder.raw_decode(stripped)
    except _CustomJsonException as exc:
        return ParseRejection(
            reason=exc.reason,
            detail=exc.detail,
            field_path=exc.field_path,
        )
    except json.JSONDecodeError as exc:
        return ParseRejection(
            reason=ParseRejectionReason.INVALID_JSON,
            detail=f"JSON decoding error: {exc.msg} at line {exc.lineno} col {exc.colno}.",
            field_path="$",
        )

    # Check for trailing content after valid JSON object
    trailing = stripped[end_idx:].strip()
    if trailing:
        return ParseRejection(
            reason=ParseRejectionReason.TRAILING_CONTENT,
            detail=f"Trailing content detected after JSON object: {trailing[:50]!r}.",
            field_path="$",
        )

    if not isinstance(parsed_obj, dict):
        return ParseRejection(
            reason=ParseRejectionReason.WRONG_TYPE,
            detail=f"Expected JSON root object, got {type(parsed_obj).__name__}.",
            field_path="$",
        )

    # 5. Depth check
    if _measure_depth(parsed_obj) > _MAX_DEPTH:
        return ParseRejection(
            reason=ParseRejectionReason.DEPTH_EXCEEDED,
            detail=f"JSON nesting depth exceeds maximum of {_MAX_DEPTH}.",
            field_path="$",
        )

    # 6. Structural & Field Validation
    required_top_level = {
        "evidenceState",
        "observedFacts",
        "correlations",
        "hypotheses",
        "conclusion",
        "missingEvidence",
        "recommendedInvestigations",
    }

    # Check for unknown top-level keys
    for k in parsed_obj:
        if k not in required_top_level:
            return ParseRejection(
                reason=ParseRejectionReason.UNKNOWN_KEY,
                detail=f"Unknown top-level property {k!r}.",
                field_path=f"$.{k}",
            )

    # Check for missing required top-level keys
    for req_key in sorted(required_top_level):
        if req_key not in parsed_obj:
            return ParseRejection(
                reason=ParseRejectionReason.MISSING_REQUIRED_KEY,
                detail=f"Missing required property {req_key!r}.",
                field_path=f"$.{req_key}",
            )

    # Validate evidenceState
    raw_ev_state = parsed_obj["evidenceState"]
    if not isinstance(raw_ev_state, str):
        return ParseRejection(
            reason=ParseRejectionReason.WRONG_TYPE,
            detail=f"evidenceState must be string, got {type(raw_ev_state).__name__}.",
            field_path="$.evidenceState",
        )
    if raw_ev_state not in _ALLOWED_EVIDENCE_STATES:
        return ParseRejection(
            reason=ParseRejectionReason.ENUM_VIOLATION,
            detail=f"evidenceState {raw_ev_state!r} not in {sorted(_ALLOWED_EVIDENCE_STATES)}.",
            field_path="$.evidenceState",
        )
    evidence_state = EvidenceState(raw_ev_state)

    # Validate observedFacts
    raw_facts = parsed_obj["observedFacts"]
    if not isinstance(raw_facts, list):
        return ParseRejection(
            reason=ParseRejectionReason.WRONG_TYPE,
            detail=f"observedFacts must be array, got {type(raw_facts).__name__}.",
            field_path="$.observedFacts",
        )
    if len(raw_facts) > _MAX_OBSERVED_FACTS:
        return ParseRejection(
            reason=ParseRejectionReason.ARRAY_TOO_LONG,
            detail=f"observedFacts count {len(raw_facts)} exceeds max {_MAX_OBSERVED_FACTS}.",
            field_path="$.observedFacts",
        )

    parsed_facts: list[ParsedFact] = []
    for i, fact_obj in enumerate(raw_facts):
        path = f"$.observedFacts[{i}]"
        if not isinstance(fact_obj, dict):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "Item must be object", path)
        for k in fact_obj:
            if k not in ("statement", "evidenceIds"):
                return ParseRejection(ParseRejectionReason.UNKNOWN_KEY, f"Unknown property {k!r}", f"{path}.{k}")
        if "statement" not in fact_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'statement'", f"{path}.statement")
        if "evidenceIds" not in fact_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'evidenceIds'", f"{path}.evidenceIds")

        stmt = fact_obj["statement"]
        if not isinstance(stmt, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "'statement' must be string", f"{path}.statement")
        if len(stmt) > _MAX_STATEMENT_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"statement length exceeds {_MAX_STATEMENT_CHARS}", f"{path}.statement")

        ev_ids_raw = fact_obj["evidenceIds"]
        outcome_ev_ids = _validate_evidence_ids(ev_ids_raw, f"{path}.evidenceIds")
        if isinstance(outcome_ev_ids, ParseRejection):
            return outcome_ev_ids
        parsed_facts.append(ParsedFact(statement=stmt, evidence_ids=outcome_ev_ids))

    # Validate correlations
    raw_corrs = parsed_obj["correlations"]
    if not isinstance(raw_corrs, list):
        return ParseRejection(ParseRejectionReason.WRONG_TYPE, "correlations must be array", "$.correlations")
    if len(raw_corrs) > _MAX_CORRELATIONS:
        return ParseRejection(ParseRejectionReason.ARRAY_TOO_LONG, f"correlations count exceeds {_MAX_CORRELATIONS}", "$.correlations")

    parsed_correlations: list[ParsedCorrelation] = []
    for i, corr_obj in enumerate(raw_corrs):
        path = f"$.correlations[{i}]"
        if not isinstance(corr_obj, dict):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "Item must be object", path)
        for k in corr_obj:
            if k not in ("statement", "evidenceIds", "confidence"):
                return ParseRejection(ParseRejectionReason.UNKNOWN_KEY, f"Unknown property {k!r}", f"{path}.{k}")
        if "statement" not in corr_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'statement'", f"{path}.statement")
        if "evidenceIds" not in corr_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'evidenceIds'", f"{path}.evidenceIds")
        if "confidence" not in corr_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'confidence'", f"{path}.confidence")

        stmt = corr_obj["statement"]
        if not isinstance(stmt, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "'statement' must be string", f"{path}.statement")
        if len(stmt) > _MAX_STATEMENT_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"statement length exceeds {_MAX_STATEMENT_CHARS}", f"{path}.statement")

        conf = corr_obj["confidence"]
        if not isinstance(conf, str) or conf not in _ALLOWED_CONFIDENCE:
            return ParseRejection(ParseRejectionReason.ENUM_VIOLATION, f"confidence {conf!r} not in {sorted(_ALLOWED_CONFIDENCE)}", f"{path}.confidence")

        ev_ids_raw = corr_obj["evidenceIds"]
        outcome_ev_ids = _validate_evidence_ids(ev_ids_raw, f"{path}.evidenceIds")
        if isinstance(outcome_ev_ids, ParseRejection):
            return outcome_ev_ids
        parsed_correlations.append(ParsedCorrelation(statement=stmt, evidence_ids=outcome_ev_ids, confidence=conf))

    # Validate hypotheses
    raw_hyps = parsed_obj["hypotheses"]
    if not isinstance(raw_hyps, list):
        return ParseRejection(ParseRejectionReason.WRONG_TYPE, "hypotheses must be array", "$.hypotheses")
    if len(raw_hyps) > _MAX_HYPOTHESES:
        return ParseRejection(ParseRejectionReason.ARRAY_TOO_LONG, f"hypotheses count exceeds {_MAX_HYPOTHESES}", "$.hypotheses")

    parsed_hypotheses: list[ParsedHypothesis] = []
    for i, hyp_obj in enumerate(raw_hyps):
        path = f"$.hypotheses[{i}]"
        if not isinstance(hyp_obj, dict):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "Item must be object", path)
        for k in hyp_obj:
            if k not in ("statement", "evidenceIds", "confidence", "discriminatingObservation"):
                return ParseRejection(ParseRejectionReason.UNKNOWN_KEY, f"Unknown property {k!r}", f"{path}.{k}")
        if "statement" not in hyp_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'statement'", f"{path}.statement")
        if "evidenceIds" not in hyp_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'evidenceIds'", f"{path}.evidenceIds")
        if "confidence" not in hyp_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'confidence'", f"{path}.confidence")
        if "discriminatingObservation" not in hyp_obj:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'discriminatingObservation'", f"{path}.discriminatingObservation")

        stmt = hyp_obj["statement"]
        if not isinstance(stmt, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "'statement' must be string", f"{path}.statement")
        if len(stmt) > _MAX_STATEMENT_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"statement length exceeds {_MAX_STATEMENT_CHARS}", f"{path}.statement")

        conf = hyp_obj["confidence"]
        if not isinstance(conf, str) or conf not in _ALLOWED_CONFIDENCE:
            return ParseRejection(ParseRejectionReason.ENUM_VIOLATION, f"confidence {conf!r} not in {sorted(_ALLOWED_CONFIDENCE)}", f"{path}.confidence")

        disc = hyp_obj["discriminatingObservation"]
        if not isinstance(disc, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "'discriminatingObservation' must be string", f"{path}.discriminatingObservation")
        if len(disc) > _MAX_OTHER_STRING_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"discriminatingObservation length exceeds {_MAX_OTHER_STRING_CHARS}", f"{path}.discriminatingObservation")

        ev_ids_raw = hyp_obj["evidenceIds"]
        outcome_ev_ids = _validate_evidence_ids(ev_ids_raw, f"{path}.evidenceIds")
        if isinstance(outcome_ev_ids, ParseRejection):
            return outcome_ev_ids
        parsed_hypotheses.append(
            ParsedHypothesis(
                statement=stmt,
                evidence_ids=outcome_ev_ids,
                confidence=conf,
                discriminating_observation=disc,
            )
        )

    # Validate conclusion
    raw_conclusion = parsed_obj["conclusion"]
    parsed_conclusion: ParsedConclusion | None = None
    if raw_conclusion is not None:
        path = "$.conclusion"
        if not isinstance(raw_conclusion, dict):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "conclusion must be object or null", path)
        for k in raw_conclusion:
            if k not in ("statement", "evidenceIds", "confidence"):
                return ParseRejection(ParseRejectionReason.UNKNOWN_KEY, f"Unknown property {k!r}", f"{path}.{k}")
        if "statement" not in raw_conclusion:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'statement'", f"{path}.statement")
        if "evidenceIds" not in raw_conclusion:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'evidenceIds'", f"{path}.evidenceIds")
        if "confidence" not in raw_conclusion:
            return ParseRejection(ParseRejectionReason.MISSING_REQUIRED_KEY, "Missing 'confidence'", f"{path}.confidence")

        stmt = raw_conclusion["statement"]
        if not isinstance(stmt, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "'statement' must be string", f"{path}.statement")
        if len(stmt) > _MAX_STATEMENT_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"statement length exceeds {_MAX_STATEMENT_CHARS}", f"{path}.statement")

        conf = raw_conclusion["confidence"]
        if not isinstance(conf, str) or conf not in _ALLOWED_CONFIDENCE:
            return ParseRejection(ParseRejectionReason.ENUM_VIOLATION, f"confidence {conf!r} not in {sorted(_ALLOWED_CONFIDENCE)}", f"{path}.confidence")

        ev_ids_raw = raw_conclusion["evidenceIds"]
        outcome_ev_ids = _validate_evidence_ids(ev_ids_raw, f"{path}.evidenceIds")
        if isinstance(outcome_ev_ids, ParseRejection):
            return outcome_ev_ids
        parsed_conclusion = ParsedConclusion(statement=stmt, evidence_ids=outcome_ev_ids, confidence=conf)

    # Validate missingEvidence
    raw_missing = parsed_obj["missingEvidence"]
    if not isinstance(raw_missing, list):
        return ParseRejection(ParseRejectionReason.WRONG_TYPE, "missingEvidence must be array", "$.missingEvidence")
    if len(raw_missing) > _MAX_MISSING_EVIDENCE:
        return ParseRejection(ParseRejectionReason.ARRAY_TOO_LONG, f"missingEvidence count exceeds {_MAX_MISSING_EVIDENCE}", "$.missingEvidence")
    parsed_missing: list[str] = []
    for i, item in enumerate(raw_missing):
        path = f"$.missingEvidence[{i}]"
        if not isinstance(item, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "Item must be string", path)
        if len(item) > _MAX_OTHER_STRING_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"String length exceeds {_MAX_OTHER_STRING_CHARS}", path)
        parsed_missing.append(item)

    # Validate recommendedInvestigations
    raw_rec = parsed_obj["recommendedInvestigations"]
    if not isinstance(raw_rec, list):
        return ParseRejection(ParseRejectionReason.WRONG_TYPE, "recommendedInvestigations must be array", "$.recommendedInvestigations")
    if len(raw_rec) > _MAX_RECOMMENDED_INVESTIGATIONS:
        return ParseRejection(ParseRejectionReason.ARRAY_TOO_LONG, f"recommendedInvestigations count exceeds {_MAX_RECOMMENDED_INVESTIGATIONS}", "$.recommendedInvestigations")
    parsed_recs: list[str] = []
    for i, item in enumerate(raw_rec):
        path = f"$.recommendedInvestigations[{i}]"
        if not isinstance(item, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "Item must be string", path)
        if len(item) > _MAX_OTHER_STRING_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"String length exceeds {_MAX_OTHER_STRING_CHARS}", path)
        parsed_recs.append(item)

    return ParsedResponse(
        evidence_state=evidence_state,
        observed_facts=tuple(parsed_facts),
        correlations=tuple(parsed_correlations),
        hypotheses=tuple(parsed_hypotheses),
        conclusion=parsed_conclusion,
        missing_evidence=tuple(parsed_missing),
        recommended_investigations=tuple(parsed_recs),
    )


def _validate_evidence_ids(raw_ids: Any, path: str) -> tuple[str, ...] | ParseRejection:
    if not isinstance(raw_ids, list):
        return ParseRejection(ParseRejectionReason.WRONG_TYPE, "'evidenceIds' must be array", path)
    if len(raw_ids) < _MIN_EVIDENCE_IDS:
        return ParseRejection(ParseRejectionReason.MISSING_EVIDENCE_IDS, f"'evidenceIds' must contain at least {_MIN_EVIDENCE_IDS} item", path)
    if len(raw_ids) > _MAX_EVIDENCE_IDS:
        return ParseRejection(ParseRejectionReason.ARRAY_TOO_LONG, f"'evidenceIds' length exceeds {_MAX_EVIDENCE_IDS}", path)
    validated: list[str] = []
    for i, ev_id in enumerate(raw_ids):
        item_path = f"{path}[{i}]"
        if not isinstance(ev_id, str):
            return ParseRejection(ParseRejectionReason.WRONG_TYPE, "evidence id must be string", item_path)
        if len(ev_id) > _MAX_OTHER_STRING_CHARS:
            return ParseRejection(ParseRejectionReason.STRING_TOO_LONG, f"evidence id length exceeds {_MAX_OTHER_STRING_CHARS}", item_path)
        validated.append(ev_id)
    return tuple(validated)
