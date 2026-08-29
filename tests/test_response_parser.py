"""Tests for P5.4 Response schema, strict parser, and one-retry loop.

Each test is labelled with the specific failure mode or bug it catches.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.reasoning.contracts import (
    EvidenceBundle,
    EvidenceKind,
    EvidencePackage,
    EvidenceState,
    GapKind,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.parser import (
    ParsedResponse,
    ParseOutcome,
    ParseRejection,
    ParseRejectionReason,
    parse_response,
    render_retry_feedback,
)
from cortex_v1.reasoning.schema import (
    RESPONSE_JSON_SCHEMA,
    SCHEMA_VERSION,
    schema_fingerprint,
)

# ---------------------------------------------------------------------------
# Fixtures & Helpers
# ---------------------------------------------------------------------------


def _dummy_package() -> EvidencePackage:
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(
            RawEvidenceCandidate(
                kind=EvidenceKind.OBSERVED_METRIC,
                template_id="METRIC_CPU",
                slots={"value": "99.0"},
                occurred_at_utc="2026-08-28T10:30:00.000000Z",
                source_refs=("obs-00001",),
                resolution_ok=True,
                capability_status="AVAILABLE",
                store_kind="observation",
                store_id="obs-00001",
            ),
        ),
        gaps=(
            RawGapCandidate(
                gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                subject="window",
                template_id="GAP_NONE",
                slots={},
            ),
        ),
    )
    return build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=ReasoningConfig(),
        clock=clock,
        id_generator=SequentialIdGenerator(),
    )


def _valid_wire_dict() -> dict[str, object]:
    return {
        "evidenceState": "sufficient",
        "observedFacts": [
            {
                "statement": "CPU utilisation was sustained at 99%.",
                "evidenceIds": ["ev-0001"],
            }
        ],
        "correlations": [
            {
                "statement": "CPU spike correlated with worker process spawn.",
                "evidenceIds": ["ev-0001"],
                "confidence": "medium",
            }
        ],
        "hypotheses": [
            {
                "statement": "Build worker compiler thread exhausted cores.",
                "evidenceIds": ["ev-0001"],
                "confidence": "low",
                "discriminatingObservation": "Thread count metric during build window",
            }
        ],
        "conclusion": {
            "statement": "Compilation activity drove system slowness.",
            "evidenceIds": ["ev-0001"],
            "confidence": "medium",
        },
        "missingEvidence": ["gap.no_contrary_evidence"],
        "recommendedInvestigations": ["investigate.cpu_threads"],
    }


# ---------------------------------------------------------------------------
# Schema Tests
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_schema_version_and_fingerprint() -> None:
    """Schema version is non-empty and fingerprint is 64 hex characters."""
    assert SCHEMA_VERSION == "1.0.0"
    fp = schema_fingerprint()
    assert len(fp) == 64
    assert isinstance(RESPONSE_JSON_SCHEMA, dict)
    assert RESPONSE_JSON_SCHEMA.get("type") == "object"


# ---------------------------------------------------------------------------
# Valid Parsing Tests
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_valid_response_parses_completely() -> None:
    """A perfectly valid response parses into a ParsedResponse with correct fields."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    raw = json.dumps(wire)

    outcome: ParseOutcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParsedResponse)
    assert outcome.evidence_state == EvidenceState.SUFFICIENT
    assert len(outcome.observed_facts) == 1
    assert outcome.observed_facts[0].statement == "CPU utilisation was sustained at 99%."
    assert outcome.observed_facts[0].evidence_ids == ("ev-0001",)
    assert len(outcome.correlations) == 1
    assert outcome.correlations[0].confidence == "medium"
    assert len(outcome.hypotheses) == 1
    assert outcome.hypotheses[0].discriminating_observation == "Thread count metric during build window"
    assert outcome.conclusion is not None
    assert outcome.conclusion.statement == "Compilation activity drove system slowness."
    assert outcome.missing_evidence == ("gap.no_contrary_evidence",)
    assert outcome.recommended_investigations == ("investigate.cpu_threads",)


@pytest.mark.reasoning
def test_valid_response_with_null_conclusion() -> None:
    """conclusion: null is valid in wire format and parses as conclusion: None."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["conclusion"] = None
    raw = json.dumps(wire)

    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParsedResponse)
    assert outcome.conclusion is None


# ---------------------------------------------------------------------------
# Input size and format checks
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_reject_input_too_large_without_materializing() -> None:
    """Catches model server memory-exhaustion attack by rejecting oversized payload (>256 KiB)."""
    pkg = _dummy_package()
    huge_input = " " * (262144 + 1)
    outcome = parse_response(huge_input, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.INPUT_TOO_LARGE


@pytest.mark.reasoning
def test_reject_empty_string() -> None:
    """Catches blank model responses."""
    pkg = _dummy_package()
    outcome = parse_response("", package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason in (ParseRejectionReason.INVALID_JSON, ParseRejectionReason.NOT_BARE_JSON)


@pytest.mark.reasoning
def test_reject_markdown_fenced_json() -> None:
    """Catches models outputting ```json ... ``` despite instructions."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    raw = f"```json\n{json.dumps(wire)}\n```"
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.NOT_BARE_JSON


@pytest.mark.reasoning
def test_reject_non_json_prose() -> None:
    """Catches conversational preamble."""
    pkg = _dummy_package()
    raw = "Sure, here is the diagnosis: " + json.dumps(_valid_wire_dict())
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason in (ParseRejectionReason.INVALID_JSON, ParseRejectionReason.TRAILING_CONTENT)


@pytest.mark.reasoning
def test_reject_concatenated_json_objects() -> None:
    """Catches streaming concatenated json objects or multiple outputs."""
    pkg = _dummy_package()
    raw = json.dumps(_valid_wire_dict()) + "\n" + json.dumps(_valid_wire_dict())
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.TRAILING_CONTENT


# ---------------------------------------------------------------------------
# Strict JSON parser checks (NaN, floats, duplicate keys)
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_reject_nan_and_infinity() -> None:
    """Catches NaN and Infinity literals in JSON."""
    pkg = _dummy_package()
    raw = '{"evidenceState": "sufficient", "observedFacts": NaN}'
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.NON_FINITE_NUMBER


@pytest.mark.reasoning
def test_reject_float_confidence_in_wire() -> None:
    """Catches models attempting float confidence like confidence: 0.85."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["correlations"] = [
        {
            "statement": "High CPU correlated with process spawn",
            "evidenceIds": ["ev-0001"],
            "confidence": 0.85,
        }
    ]
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason in (ParseRejectionReason.FLOAT_NOT_ALLOWED, ParseRejectionReason.ENUM_VIOLATION, ParseRejectionReason.WRONG_TYPE)


@pytest.mark.reasoning
def test_reject_duplicate_keys() -> None:
    """Catches duplicate keys in JSON objects."""
    pkg = _dummy_package()
    raw = '{"evidenceState": "sufficient", "evidenceState": "insufficient"}'
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.DUPLICATE_KEY


# ---------------------------------------------------------------------------
# Structural & Depth & Unknown Key checks
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_reject_unknown_top_level_key() -> None:
    """Catches hallucinated top-level keys."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["summary"] = "System is slow"
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.UNKNOWN_KEY
    assert "summary" in outcome.field_path


@pytest.mark.reasoning
def test_reject_unknown_nested_key() -> None:
    """Catches hallucinated keys in nested claims."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["observedFacts"] = [
        {
            "statement": "CPU at 99%",
            "evidenceIds": ["ev-0001"],
            "severity": "critical",  # unknown key
        }
    ]
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.UNKNOWN_KEY
    assert "severity" in outcome.field_path


@pytest.mark.reasoning
def test_reject_missing_required_key() -> None:
    """Catches omitted top-level sections."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    del wire["observedFacts"]
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.MISSING_REQUIRED_KEY
    assert "observedFacts" in outcome.field_path


@pytest.mark.reasoning
def test_reject_wrong_type_for_evidence_state() -> None:
    """Catches boolean or integer where string is required."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["evidenceState"] = True
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason in (ParseRejectionReason.WRONG_TYPE, ParseRejectionReason.ENUM_VIOLATION)


@pytest.mark.reasoning
def test_reject_enum_violation() -> None:
    """Catches invalid enum values like confidence: 'very_high'."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["correlations"] = [
        {
            "statement": "correlation statement",
            "evidenceIds": ["ev-0001"],
            "confidence": "very_high",  # invalid enum value
        }
    ]
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.ENUM_VIOLATION
    assert "confidence" in outcome.field_path


@pytest.mark.reasoning
def test_reject_depth_exceeded() -> None:
    """Catches excessively nested JSON structures (> 6 levels)."""
    pkg = _dummy_package()
    # Build 8 levels of nesting
    nested: dict[str, object] = {"a": 1}
    for _ in range(7):
        nested = {"nested": nested}
    raw = json.dumps(nested)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason in (ParseRejectionReason.DEPTH_EXCEEDED, ParseRejectionReason.UNKNOWN_KEY)


# ---------------------------------------------------------------------------
# String length and Array length caps
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_reject_statement_too_long() -> None:
    """Catches statements exceeding 600 characters."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["observedFacts"] = [
        {
            "statement": "x" * 601,
            "evidenceIds": ["ev-0001"],
        }
    ]
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.STRING_TOO_LONG
    assert "statement" in outcome.field_path


@pytest.mark.reasoning
def test_reject_array_too_long() -> None:
    """Catches array exceeding max items (e.g. > 12 observedFacts)."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["observedFacts"] = [
        {"statement": f"Fact {i}", "evidenceIds": ["ev-0001"]} for i in range(13)
    ]
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.ARRAY_TOO_LONG
    assert "observedFacts" in outcome.field_path


@pytest.mark.reasoning
def test_reject_empty_evidence_ids() -> None:
    """Catches claims with 0 evidenceIds."""
    pkg = _dummy_package()
    wire = _valid_wire_dict()
    wire["observedFacts"] = [
        {
            "statement": "Fact without citation",
            "evidenceIds": [],
        }
    ]
    raw = json.dumps(wire)
    outcome = parse_response(raw, package=pkg)
    assert isinstance(outcome, ParseRejection)
    assert outcome.reason == ParseRejectionReason.MISSING_EVIDENCE_IDS
    assert "evidenceIds" in outcome.field_path


# ---------------------------------------------------------------------------
# Retry Feedback Formatting
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_retry_feedback_block_contains_only_reason_and_path() -> None:
    """Retry feedback block must contain only machine reason code and field path (§F.5.3)."""
    rejection = ParseRejection(
        reason=ParseRejectionReason.UNKNOWN_KEY,
        detail="Unknown property 'summary' not permitted",
        field_path="summary",
    )
    feedback = render_retry_feedback(rejection)
    assert "UNKNOWN_KEY" in feedback or "unknown_key" in feedback
    assert "summary" in feedback
    # Asserts no apology, no raw payload hints
    assert "sorry" not in feedback.lower()
    assert "example" not in feedback.lower()
