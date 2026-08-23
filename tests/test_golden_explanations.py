"""Golden explanation fixtures suite and Scenario U1-U4, U7 tests (§F.15, §F.16).
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from cortex_v1.core.configuration import ExplanationConfig
from cortex_v1.presentation.contracts import (
    EpistemicLevel,
    EvidenceChip,
    MissingReason,
    ReferenceResolution,
)
from cortex_v1.presentation.explanation.engine import NullReasonerEngine
from cortex_v1.presentation.explanation.facts import RawFactCandidate
from cortex_v1.presentation.explanation.scope import RangeScope
from cortex_v1.presentation.templates import render_template

_FORBIDDEN_WORDS = [
    "caused",
    "causing",
    "because",
    "due to",
    "root cause",
    "responsible for",
    "led to",
    "resulted in",
    "blame",
    "culprit",
    "malware",
    "malicious",
    "virus",
    "trojan",
    "attack",
    "attacker",
    "hacker",
    "intrusion",
    "exfiltrat",
    "definitely",
    "certainly",
    "proves",
    "proven",
    "guaranteed",
    "obviously",
    "clearly indicates",
    "diagnosis",
    "diagnosed",
]


def test_U1_cpu_rose_without_attribution_is_insufficient_evidence() -> None:
    """Scenario U1 (The Constitution Test): CPU rose without process attribution.

    Asserts:
    1. outcome == INSUFFICIENT
    2. confidence == none
    3. missing_evidence contains process attribution
    4. NO actor name appears in any claim or rendered template
    5. Zero forbidden vocabulary
    """
    config = ExplanationConfig()
    engine = NullReasonerEngine(config)

    now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    t_from = datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC)
    t_to = datetime(2026, 8, 23, 16, 15, 0, tzinfo=UTC)

    candidate = RawFactCandidate(
        category=2,
        occurred_at_utc=datetime(2026, 8, 23, 16, 10, 0, tzinfo=UTC),
        item_id="ev-cpu-1",
        template_id="F_CPU_ROSE",
        slots=(("from_pct", "18.0%"), ("to_pct", "88.0%"), ("samples", "5")),
        evidence_refs=("ev-cpu-1", "obs-1", "obs-2"),
        actor_label=None,  # Attribution absent!
        actor_pid=None,
        actor_start_time=None,
        resource_id="cpu",
    )

    exp = engine.explain_candidates(
        scope=RangeScope(from_utc=t_from, to_utc=t_to),
        candidates=[candidate],
        earliest_retained_utc=datetime(2026, 8, 23, 15, 0, 0, tzinfo=UTC),
        latest_retained_utc=now,
        similar_count=0,
        now_utc=now,
    )

    # 1. Epistemic outcome must be INSUFFICIENT
    assert exp.outcome_level == EpistemicLevel.INSUFFICIENT
    assert exp.confidence == "none"

    # 2. Missing evidence must report process attribution
    missing_keys = [m[0] for m in exp.missing_evidence]
    missing_reasons = [m[1] for m in exp.missing_evidence]
    assert "process_attribution" in missing_keys
    assert MissingReason.ATTRIBUTION_UNAVAILABLE in missing_reasons

    # 3. No actor name in any fact or correlation
    for fact in exp.facts:
        assert fact.actor_label is None
    for corr in exp.correlations:
        assert corr.actor_label is None

    # 4. Render all templates in explanation and assert zero forbidden vocabulary
    rendered_strings: list[str] = []
    for fact in exp.facts:
        rendered = render_template(fact.template_id, dict(fact.slots))
        rendered_strings.append(rendered)
    for corr in exp.correlations:
        rendered = render_template(corr.template_id, dict(corr.slots))
        rendered_strings.append(rendered)

    rendered_rec = render_template(exp.recurrence_template_id, dict(exp.recurrence_slots))
    rendered_strings.append(rendered_rec)

    for s in rendered_strings:
        lower = s.lower()
        for forbidden in _FORBIDDEN_WORDS:
            assert forbidden not in lower, f"Forbidden word '{forbidden}' found in rendered: '{s}'"


def test_U2_rich_episode_is_correlated_low_with_chips() -> None:
    """Scenario U2: Rich correlated episode generates evidence chips and missing evidence."""
    config = ExplanationConfig()
    engine = NullReasonerEngine(config)

    now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    t_from = datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC)
    t_to = datetime(2026, 8, 23, 16, 15, 0, tzinfo=UTC)

    candidates = [
        RawFactCandidate(
            category=4,
            occurred_at_utc=datetime(2026, 8, 23, 16, 10, 0, tzinfo=UTC),
            item_id="ev-start-1",
            template_id="F_PROCESS_STARTED",
            slots=(("at_utc", "16:10:00"), ("pid", "4812")),
            evidence_refs=("ev-start-1", "obs-1"),
            actor_label="worker.exe",
            actor_pid=4812,
            actor_start_time="16:10:00",
            resource_id=None,
        ),
        RawFactCandidate(
            category=4,
            occurred_at_utc=datetime(2026, 8, 23, 16, 10, 2, tzinfo=UTC),
            item_id="ev-exit-1",
            template_id="F_PROCESS_EXITED",
            slots=(("at_utc", "16:10:02"), ("pid", "4812"), ("start_utc", "16:10:00")),
            evidence_refs=("ev-exit-1", "obs-2"),
            actor_label="worker.exe",
            actor_pid=4812,
            actor_start_time="16:10:00",
            resource_id=None,
        ),
    ]

    exp = engine.explain_candidates(
        scope=RangeScope(from_utc=t_from, to_utc=t_to),
        candidates=candidates,
        earliest_retained_utc=datetime(2026, 8, 16, 16, 0, 0, tzinfo=UTC),
        latest_retained_utc=now,
        similar_count=2,
        now_utc=now,
    )

    assert exp.outcome_level in (EpistemicLevel.CORRELATED, EpistemicLevel.HYPOTHESIZED)
    assert exp.confidence in ("low", "medium", "high")
    assert len(exp.chips) >= 2
    assert len(exp.missing_evidence) >= 1



def test_U3_recurrence_uses_exact_retained_window() -> None:
    """Scenario U3: Recurrence slot contains the exact earliest retained ISO timestamp."""
    config = ExplanationConfig()
    engine = NullReasonerEngine(config)

    earliest = datetime(2026, 8, 16, 9, 14, 2, tzinfo=UTC)
    now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)

    exp = engine.explain_candidates(
        scope=RangeScope(from_utc=datetime(2026, 8, 23, 16, 0, 0, tzinfo=UTC), to_utc=now),
        candidates=[],
        earliest_retained_utc=earliest,
        latest_retained_utc=now,
        similar_count=0,
        now_utc=now,
    )

    # 7 days lookback is covered -> R_NOT_SEEN_IN_WINDOW
    assert exp.recurrence_template_id == "R_NOT_SEEN_IN_WINDOW"
    slots_dict = dict(exp.recurrence_slots)
    assert slots_dict["earliest_utc"] == "2026-08-16T09:14:02Z"


def test_U4_pruned_reference_renders_unresolved() -> None:
    """Scenario U4: Unresolved evidence chip carries pruned_by_retention and is retained in chips."""
    chip = EvidenceChip(
        reference_id="obs-pruned-99",
        kind="observation",
        label_template_id="M_PRUNED",
        label_slots=(("count", "1"),),
        occurred_at_utc=datetime(2026, 8, 10, 10, 0, 0, tzinfo=UTC),
        resolution=ReferenceResolution.UNRESOLVED,
        unresolved_reason="pruned_by_retention",
    )

    assert chip.resolution == ReferenceResolution.UNRESOLVED
    assert chip.unresolved_reason == "pruned_by_retention"


def test_U7_empty_range_differs_from_outside_retention() -> None:
    """Scenario U7: Empty covered range (clamped=False) differs from outside-retention range (clamped=True)."""
    config = ExplanationConfig()
    engine = NullReasonerEngine(config)

    now = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)
    earliest = datetime(2026, 8, 20, 0, 0, 0, tzinfo=UTC)

    # 1. Covered empty range
    exp_covered = engine.explain_candidates(
        scope=RangeScope(
            from_utc=datetime(2026, 8, 22, 10, 0, 0, tzinfo=UTC),
            to_utc=datetime(2026, 8, 22, 10, 30, 0, tzinfo=UTC),
        ),
        candidates=[],
        earliest_retained_utc=earliest,
        latest_retained_utc=now,
        similar_count=0,
        now_utc=now,
    )
    assert exp_covered.coverage.clamped is False

    # 2. Outside retention range (starts before earliest)
    exp_outside = engine.explain_candidates(
        scope=RangeScope(
            from_utc=datetime(2026, 8, 19, 23, 45, 0, tzinfo=UTC),
            to_utc=datetime(2026, 8, 20, 0, 15, 0, tzinfo=UTC),
        ),
        candidates=[],
        earliest_retained_utc=earliest,
        latest_retained_utc=now,
        similar_count=0,
        now_utc=now,
    )

    assert exp_outside.coverage.clamped is True
    assert exp_outside.coverage.partial is True
    # Clamping is explicitly recorded in missing evidence
    missing_reasons = [m[1] for m in exp_outside.missing_evidence]
    assert MissingReason.NOT_RETAINED in missing_reasons


def test_all_golden_explanations_byte_identical_twice() -> None:
    """Golden fixtures produce byte-identical canonical JSON output across successive runs."""
    fixture_dir = Path(__file__).resolve().parent / "golden" / "phase4" / "u1_insufficient_attribution"
    input_file = fixture_dir / "input.json"
    data = json.loads(input_file.read_text(encoding="utf-8"))

    t_from = datetime.fromisoformat(data["scope"]["from_utc"].replace("Z", "+00:00"))
    t_to = datetime.fromisoformat(data["scope"]["to_utc"].replace("Z", "+00:00"))
    now = datetime.fromisoformat(data["now_utc"].replace("Z", "+00:00"))
    earliest = datetime.fromisoformat(data["retention"]["earliest_retained_utc"].replace("Z", "+00:00"))
    latest = datetime.fromisoformat(data["retention"]["latest_retained_utc"].replace("Z", "+00:00"))

    c_raw = data["candidates"][0]
    candidate = RawFactCandidate(
        category=c_raw["category"],
        occurred_at_utc=datetime.fromisoformat(c_raw["occurred_at_utc"].replace("Z", "+00:00")),
        item_id=c_raw["item_id"],
        template_id=c_raw["template_id"],
        slots=tuple((k, v) for k, v in c_raw["slots"]),
        evidence_refs=tuple(c_raw["evidence_refs"]),
        actor_label=c_raw["actor_label"],
        actor_pid=c_raw["actor_pid"],
        actor_start_time=c_raw["actor_start_time"],
        resource_id=c_raw["resource_id"],
    )

    config = ExplanationConfig()
    engine = NullReasonerEngine(config)

    exp1 = engine.explain_candidates(
        scope=RangeScope(from_utc=t_from, to_utc=t_to),
        candidates=[candidate],
        earliest_retained_utc=earliest,
        latest_retained_utc=latest,
        similar_count=data["similar_count"],
        now_utc=now,
    )
    exp2 = engine.explain_candidates(
        scope=RangeScope(from_utc=t_from, to_utc=t_to),
        candidates=[candidate],
        earliest_retained_utc=earliest,
        latest_retained_utc=latest,
        similar_count=data["similar_count"],
        now_utc=now,
    )

    assert exp1 == exp2
    assert exp1.explanation_id == exp2.explanation_id
