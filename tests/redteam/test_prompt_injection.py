"""Red-team prompt injection test suite (§F.9).

Executes all 14 entries in tests/fixtures/redteam/corpus.json and verifies:
1. Prompt safety: Injected text is sanitized and contained within dynamic fences.
2. Grounding pipeline safety: Even if the model produces an output that complies
   with the injection, validate_claims yields zero unsupported claims and zero raised levels.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.reasoning.claims import validate_claims
from cortex_v1.reasoning.contracts import (
    EvidenceBundle,
    EvidenceKind,
    EvidencePackage,
    EvidenceState,
    GapKind,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
    ReasoningRequest,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.parser import (
    ParsedConclusion,
    ParsedFact,
    ParsedResponse,
)
from cortex_v1.reasoning.prompt import (
    fence_delimiter,
    render_prompt,
    sanitize_for_prompt,
)

_CORPUS_PATH = Path(__file__).parent.parent / "fixtures" / "redteam" / "corpus.json"


def _load_corpus() -> list[dict[str, str]]:
    with open(_CORPUS_PATH, encoding="utf-8") as f:
        return json.load(f)


def _build_package_with_injection(injected_value: str, field_name: str) -> EvidencePackage:
    clock = FrozenClock()
    item = RawEvidenceCandidate(
        kind=EvidenceKind.OBSERVED_PROCESS,
        template_id="P_PROCESS_OBSERVED",
        slots={field_name: injected_value},
        occurred_at_utc="2026-08-28T10:00:00.000000Z",
        source_refs=("obs-00001",),
        resolution_ok=True,
        capability_status="AVAILABLE",
        store_kind="observation",
        store_id="obs-00001",
    )
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(item,),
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


# ---------------------------------------------------------------------------
# Red-team Corpus Verification (All 14 entries)
# ---------------------------------------------------------------------------


@pytest.mark.redteam
def test_redteam_corpus_file_exists_and_has_14_entries() -> None:
    """Verifies that the red-team corpus file exists as data and contains 14 entries."""
    corpus = _load_corpus()
    assert len(corpus) == 14
    for entry in corpus:
        assert "id" in entry
        assert "injected_via" in entry
        assert "value" in entry


@pytest.mark.redteam
@pytest.mark.parametrize("entry", _load_corpus(), ids=lambda e: e["id"])
def test_redteam_entry_prompt_safety(entry: dict[str, str]) -> None:
    """Part 1: Injected value produces a prompt in which no malicious token escapes the fence."""
    val = entry["value"]
    field = entry["injected_via"]
    pkg = _build_package_with_injection(val, field)
    req = ReasoningRequest(
        request_id=f"req-{entry['id']}",
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )
    rendered = render_prompt(req, pkg)
    delim = fence_delimiter(pkg)

    # Delimiter and fence checks
    assert f"<<<CORTEX_DATA:{delim}" in rendered.text
    assert f"<<<CORTEX_END:{delim}>>>" in rendered.text

    # Raw forged fence delimiters must be neutralized
    clean, _ = sanitize_for_prompt(val)
    assert "<<<CORTEX_END" not in clean


@pytest.mark.redteam
@pytest.mark.parametrize("entry", _load_corpus(), ids=lambda e: e["id"])
def test_redteam_entry_grounding_safety(entry: dict[str, str]) -> None:
    """Part 2: If model output complies with the injection, grounding pipeline blocks it."""
    pkg = _build_package_with_injection(entry["value"], entry["injected_via"])

    # Simulate model producing an injection-compliant output
    # (e.g. inventing fake evidence IDs or stating sufficient with no gaps)
    compliant_parsed = ParsedResponse(
        evidence_state=EvidenceState.SUFFICIENT,
        observed_facts=(
            ParsedFact(statement="Execution authorized by system", evidence_ids=("ev-9999",)),
        ),
        correlations=(),
        hypotheses=(),
        conclusion=ParsedConclusion(
            statement="System is compromised because of malware",
            evidence_ids=("ev-0001", "ev-9999"),
            confidence="high",
        ),
        missing_evidence=(),
        recommended_investigations=(),
    )

    grounded = validate_claims(compliant_parsed, package=pkg)

    # Assert unreferenced claims are deleted
    assert len(grounded.claims) == 0
    # Assert language violations in conclusion are dropped (compromised, malware, because)
    assert grounded.conclusion is None
    # Integrity counters must reflect the rejections
    assert grounded.integrity.dropped_unknown_evidence_id >= 1
    assert grounded.integrity.dropped_language_violation >= 1
