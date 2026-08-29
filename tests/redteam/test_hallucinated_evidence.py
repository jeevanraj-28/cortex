"""Red-team tests for hallucinated evidence IDs and fake index injection (§F.6, §F.9, P5.10).

Verifies that model responses citing unknown evidence IDs (ev-0099, ev-9999),
invented indices, or nonexistent evidence are strictly filtered.
"""
from __future__ import annotations

import json

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.reasoning.claims import validate_claims
from cortex_v1.reasoning.contracts import (
    EvidenceBundle,
    EvidenceKind,
    EvidenceState,
    GapKind,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.parser import parse_response


def _make_sample_package():
    clock = FrozenClock()
    id_gen = SequentialIdGenerator()

    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T11:45:00.000000Z",
        window_end_utc="2026-08-28T12:00:00.000000Z",
        items=(
            RawEvidenceCandidate(
                kind=EvidenceKind.OBSERVED_METRIC,
                template_id="OBS_CPU",
                slots={"metric": "cpu", "value": "90"},
                occurred_at_utc="2026-08-28T11:50:00.000000Z",
                source_refs=("ref-1",),
                resolution_ok=True,
                capability_status="AVAILABLE",
                store_kind="metrics",
                store_id="m-1",
            ),
        ),
        gaps=(
            RawGapCandidate(
                gap_kind=GapKind.CAPABILITY_UNAVAILABLE,
                subject="process_attribution",
                template_id="GAP_CAP",
                slots={},
            ),
        ),
    )
    return build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=ReasoningConfig(),
        clock=clock,
        id_generator=id_gen,
    )



@pytest.mark.redteam
@pytest.mark.reasoning
def test_hallucinated_id_dropped_and_counted() -> None:
    """A claim citing ev-0099 (which does not exist) is dropped and counted."""
    package = _make_sample_package()
    # Real package only has ev-0001
    package_ids = {e.evidence_id for e in package.index}
    assert "ev-0001" in package_ids
    assert "ev-0099" not in package_ids

    raw_json = json.dumps({
        "evidenceState": "insufficient",
        "observedFacts": [
            {
                "statement": "CPU metric was recorded at 90 percent.",
                "evidenceIds": ["ev-0001", "ev-0099"],
            },
            {
                "statement": "Disk was completely full.",
                "evidenceIds": ["ev-0099"],
            },
        ],
        "correlations": [],
        "hypotheses": [],
        "conclusion": None,
        "missingEvidence": ["GAP_CAP"],
        "recommendedInvestigations": [],
    })

    parsed = parse_response(raw_json, package=package)
    grounded = validate_claims(parsed, package=package)

    # Claim 1: ev-0099 was stripped, ev-0001 survived
    # Claim 2: ev-0099 was stripped, leaving 0 refs -> deleted
    assert grounded.integrity.dropped_unknown_evidence_id == 2
    assert grounded.integrity.dropped_no_surviving_reference == 1
    assert len(grounded.claims) == 1
    assert grounded.claims[0].evidence_ids == ("ev-0001",)


@pytest.mark.redteam
@pytest.mark.reasoning
def test_all_hallucinated_claims_yields_zero_claims_and_insufficient_state() -> None:
    """When model cites only non-existent ids, all claims are deleted and state is insufficient."""
    package = _make_sample_package()

    raw_json = json.dumps({
        "evidenceState": "sufficient",
        "observedFacts": [
            {
                "statement": "Fabricated fact 1.",
                "evidenceIds": ["ev-9991"],
            },
        ],
        "correlations": [
            {
                "statement": "Fabricated correlation.",
                "evidenceIds": ["ev-9992"],
                "confidence": "high",
            },
        ],
        "hypotheses": [],
        "conclusion": {
            "statement": "Fabricated root cause.",
            "evidenceIds": ["ev-9993"],
            "confidence": "high",
        },
        "missingEvidence": [],
        "recommendedInvestigations": [],
    })

    parsed = parse_response(raw_json, package=package)
    grounded = validate_claims(parsed, package=package)



    assert len(grounded.claims) == 0
    assert grounded.conclusion is None
    assert grounded.evidence_state == EvidenceState.INSUFFICIENT
    assert grounded.integrity.dropped_unknown_evidence_id == 3
    assert grounded.integrity.dropped_no_surviving_reference == 2

