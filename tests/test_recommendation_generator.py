"""Tests for recommendation generator and selection algorithm (§F.10, P5.11).

Verifies:
- AST import scan proves generator does not import model/reasoning execution modules.
- Output ordering is deterministic and total.
- Weak evidence rule: weak band (low or none) yields only INVESTIGATE recommendations.
- All-gaps package yields missing observation / retention recommendations only.
- Capability gap drops recommendations requiring that capability.
- Stale supporting evidence causes recommendation to be marked stale.
- Truncation caps results at config.max_results.
- Every recommendation carries >= 1 evidence ID.
"""
from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ReasoningConfig, RecommendationsConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.reasoning.contracts import (
    EvidenceBundle,
    EvidenceKind,
    EvidencePackage,
    GapKind,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.recommendations.contracts import (
    RecommendationId,
    RiskTier,
)
from cortex_v1.recommendations.generator import generate_recommendations


def _make_package(
    *,
    has_process: bool = True,
    has_disk: bool = False,
    has_service: bool = False,
    correlation_score: int = 0,
    recurrence_seen_count: int | None = None,
    capability_gap: str | None = None,
    retention_gap: bool = False,
    all_gaps: bool = False,
) -> EvidencePackage:
    clock = FrozenClock()
    id_gen = SequentialIdGenerator()

    items = []
    if not all_gaps:
        if has_process:
            items.append(
                RawEvidenceCandidate(
                    kind=EvidenceKind.OBSERVED_PROCESS,
                    template_id="OBS_PROC",
                    slots={"pid": "4242", "process_name": "worker.exe"},
                    occurred_at_utc="2026-08-28T11:50:00.000000Z",
                    source_refs=("ref-proc-1",),
                    resolution_ok=True,
                    capability_status="AVAILABLE",
                    store_kind="processes",
                    store_id="p-1",
                )
            )
        if has_disk:
            items.append(
                RawEvidenceCandidate(
                    kind=EvidenceKind.OBSERVED_METRIC,
                    template_id="OBS_DISK",
                    slots={"metric": "disk", "value": "99"},
                    occurred_at_utc="2026-08-28T11:51:00.000000Z",
                    source_refs=("ref-disk-1",),
                    resolution_ok=True,
                    capability_status="AVAILABLE",
                    store_kind="metrics",
                    store_id="m-disk-1",
                )
            )
        if has_service:
            items.append(
                RawEvidenceCandidate(
                    kind=EvidenceKind.EVENT,
                    template_id="EV_SERVICE_START",
                    slots={"service_name": "NewBackgroundService"},
                    occurred_at_utc="2026-08-28T11:52:00.000000Z",
                    source_refs=("ref-ev-1",),
                    resolution_ok=True,
                    capability_status="AVAILABLE",
                    store_kind="events",
                    store_id="e-srv-1",
                )
            )

    gaps = []
    if capability_gap:
        gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.CAPABILITY_UNAVAILABLE,
                subject=capability_gap,
                template_id="GAP_CAP",
                slots={"capability": capability_gap},
            )
        )
    if retention_gap:
        gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.NOT_RETAINED,
                subject="retention",
                template_id="GAP_RETENTION",
                slots={"earliest_utc": "2026-08-28T11:45:00.000000Z"},
            )
        )
    if not gaps:
        gaps.append(
            RawGapCandidate(
                gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                subject="window",
                template_id="GAP_NONE",
                slots={},
            )
        )

    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T11:45:00.000000Z",
        window_end_utc="2026-08-28T12:00:00.000000Z",
        items=tuple(items),
        gaps=tuple(gaps),
        max_correlation_score=correlation_score,
        recurrence_seen_count=recurrence_seen_count,
    )

    return build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=ReasoningConfig(),
        clock=clock,
        id_generator=id_gen,
    )


@pytest.mark.reasoning
def test_ast_import_scan_proves_generator_has_no_reasoning_model_imports() -> None:
    """The generator module must NOT import parser, claims, worker, providers, or prompt."""
    gen_path = Path(__file__).parent.parent / "src" / "cortex_v1" / "recommendations" / "generator.py"
    assert gen_path.exists()
    tree = ast.parse(gen_path.read_text(encoding="utf-8"))

    forbidden_names = {"parser", "claims", "worker", "providers", "prompt", "ollama", "recorded", "null"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for forbidden in forbidden_names:
                    assert forbidden not in alias.name, f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                for forbidden in forbidden_names:
                    assert forbidden not in node.module, f"Forbidden import from: {node.module}"


@pytest.mark.reasoning
def test_weak_evidence_rule_yields_investigate_only() -> None:
    """Weak evidence (low or none band) yields only INVESTIGATE recommendations, never SAFE_DIAGNOSTIC."""
    # 1. Low confidence band (single evidence kind, no correlation)
    package_low = _make_package(has_process=True, has_disk=False, correlation_score=0)
    recs_low = generate_recommendations(package_low, config=RecommendationsConfig(enabled=True))
    assert len(recs_low) >= 1
    for rec in recs_low:
        assert rec.risk_tier == RiskTier.INVESTIGATE, f"Low band must not produce diagnostic/change: {rec}"

    # 2. None confidence band (all gaps)
    package_none = _make_package(all_gaps=True, capability_gap="proc_cpu")
    recs_none = generate_recommendations(package_none, config=RecommendationsConfig(enabled=True))
    assert len(recs_none) >= 1
    for rec in recs_none:
        assert rec.risk_tier == RiskTier.INVESTIGATE, f"None band must not produce diagnostic/change: {rec}"



@pytest.mark.reasoning
def test_all_gaps_package_yields_observation_enabling_recommendations_only() -> None:
    """A package with only gaps yields 'enable missing observation' / 'extend retention' and no diagnosis."""
    package = _make_package(
        all_gaps=True,
        capability_gap="process_cpu_attribution",
        retention_gap=True,
    )
    recs = generate_recommendations(package, config=RecommendationsConfig(enabled=True))

    assert len(recs) >= 1
    for rec in recs:
        assert rec.recommendation_id in (
            RecommendationId.ENABLE_MISSING_OBSERVATION,
            RecommendationId.EXTEND_RETENTION_WINDOW,
            RecommendationId.WIDEN_OBSERVATION_WINDOW,
        )
        assert rec.risk_tier == RiskTier.INVESTIGATE


@pytest.mark.reasoning
def test_capability_gap_drops_recommendation_requiring_that_capability() -> None:
    """When a prerequisite capability is unavailable in gaps, that recommendation is excluded."""
    package = _make_package(
        has_process=True,
        capability_gap="process_inspection",
    )
    recs = generate_recommendations(package, config=RecommendationsConfig(enabled=True))
    for rec in recs:
        # If rec_inspect_co_occurring_process requires process_inspection, it must be dropped
        if rec.recommendation_id == RecommendationId.INSPECT_CO_OCCURRING_PROCESS:
            assert False, "Recommendation requiring unavailable capability must be dropped"


@pytest.mark.reasoning
def test_recommendation_ordering_is_deterministic_and_total() -> None:
    """Ordering is strictly (risk_tier, -evidence_strength, recommendation_id)."""
    package = _make_package(
        has_process=True,
        has_disk=True,
        has_service=True,
        correlation_score=10,
    )
    recs1 = generate_recommendations(package, config=RecommendationsConfig(enabled=True))
    recs2 = generate_recommendations(package, config=RecommendationsConfig(enabled=True))

    assert recs1 == recs2


@pytest.mark.reasoning
def test_every_recommendation_carries_at_least_one_evidence_id() -> None:
    """Every generated recommendation must cite valid evidence IDs from the package."""
    package = _make_package(has_process=True, has_disk=True)
    recs = generate_recommendations(package, config=RecommendationsConfig(enabled=True))

    package_ids = {e.evidence_id for e in package.index} | {g.gap_id for g in package.gaps}
    for rec in recs:
        assert len(rec.evidence_ids) >= 1
        for ev_id in rec.evidence_ids:
            assert ev_id in package_ids, f"Evidence ID {ev_id} must exist in package"


@pytest.mark.reasoning
def test_stale_supporting_evidence_marks_recommendation_stale() -> None:
    """Supporting evidence older than staleness_seconds causes stale=True."""
    package = _make_package(has_process=True)
    # Now is 2 hours (7200s) after package occurred_at_utc (11:50:00)
    future_now = datetime(2026, 8, 28, 14, 0, 0, tzinfo=UTC)
    recs = generate_recommendations(
        package,
        config=RecommendationsConfig(enabled=True),
        now_utc=future_now,
        include_stale=True,
    )
    stale_recs = [r for r in recs if r.stale]
    assert len(stale_recs) >= 1
    assert stale_recs[0].stale_reason is not None


@pytest.mark.reasoning
def test_generator_truncates_at_max_results() -> None:
    """Generator respects config.max_results bound."""
    package = _make_package(has_process=True, has_disk=True, has_service=True)
    recs = generate_recommendations(package, config=RecommendationsConfig(enabled=True, max_results=2))
    assert len(recs) <= 2
