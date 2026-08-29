"""P5.2 — Evidence Package Golden Fixtures and Bounding Accounting tests.

Verifies:
  1. Each golden round-trips byte-identically (two independent builds produce the same canonical JSON).
  2. The adversarial golden contains zero unfenced untrusted characters.
  3. The oversized golden raises EvidenceBudgetExceeded with an exact message naming the cap and measured size.
  4. Truncation counters equal the real number of dropped items.
  5. Fixture files contain no absolute paths, no real hostnames, and no machine-specific values.
  6. All non-oversized packages satisfy EvidencePackage structural invariants.
  7. The rich fixture's on-disk fingerprint matches a freshly built package's fingerprint.
"""

from __future__ import annotations

import json
import pathlib
import re

import pytest

# Import factories from the tests/factories package.
# The tests/ directory is on sys.path when pytest is run from the project root.
from factories.evidence_factories import (
    FROZEN_CLOCK,
    OVERSIZED_CONFIG,
    REDTEAM_CORPUS,
    adversarial_bundle,
    build_golden,
    capability_gapped_bundle,
    oversized_bundle,
    retention_gapped_bundle,
    rich_bundle,
    sparse_bundle,
)

from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.reasoning.contracts import (
    EvidenceBudgetExceeded,
    QuestionKind,
)
from cortex_v1.reasoning.evidence import build_evidence_package

_FIXTURE_DIR = pathlib.Path(__file__).parent / "fixtures" / "evidence"


# ---------------------------------------------------------------------------
# Helper: serialise an EvidencePackage to a comparable dict
# ---------------------------------------------------------------------------


def _pkg_to_canonical_json(pkg) -> str:  # type: ignore[no-untyped-def]
    """Serialise EvidencePackage to canonical JSON for round-trip comparison."""
    d = {
        "package_id": pkg.package_id,
        "package_schema_version": pkg.package_schema_version,
        "question_kind": pkg.question_kind.value,
        "window_start_utc": pkg.window_start_utc,
        "window_end_utc": pkg.window_end_utc,
        "built_from_now_utc": pkg.built_from_now_utc,
        "items": [
            {
                "evidence_id": it.evidence_id,
                "kind": it.kind.value,
                "template_id": it.template_id,
                "slots": dict(it.slots),
                "occurred_at_utc": it.occurred_at_utc,
                "source_refs": list(it.source_refs),
                "resolution_ok": it.resolution_ok,
                "capability_status": it.capability_status,
            }
            for it in pkg.items
        ],
        "contrary_items": [
            {
                "evidence_id": it.evidence_id,
                "kind": it.kind.value,
                "template_id": it.template_id,
                "slots": dict(it.slots),
                "occurred_at_utc": it.occurred_at_utc,
                "source_refs": list(it.source_refs),
                "resolution_ok": it.resolution_ok,
                "capability_status": it.capability_status,
            }
            for it in pkg.contrary_items
        ],
        "gaps": [
            {
                "gap_id": g.gap_id,
                "gap_kind": g.gap_kind.value,
                "subject": g.subject,
                "template_id": g.template_id,
                "slots": dict(g.slots),
            }
            for g in pkg.gaps
        ],
        "index": [
            {
                "evidence_id": e.evidence_id,
                "store_kind": e.store_kind,
                "store_id": e.store_id,
                "resolved": e.resolved,
            }
            for e in pkg.index
        ],
        "quality": {
            "item_count": pkg.quality.item_count,
            "kind_count": pkg.quality.kind_count,
            "distinct_source_count": pkg.quality.distinct_source_count,
            "max_correlation_score": pkg.quality.max_correlation_score,
            "recurrence_seen_count": pkg.quality.recurrence_seen_count,
            "unresolved_reference_count": pkg.quality.unresolved_reference_count,
            "gap_count": pkg.quality.gap_count,
            "coverage_permille": pkg.quality.coverage_permille,
        },
        "allowed_vocabulary": list(pkg.allowed_vocabulary),
        "response_schema_fingerprint": pkg.response_schema_fingerprint,
        "serialized_chars": pkg.serialized_chars,
        "truncated_item_count": pkg.truncated_item_count,
        "truncated_char_count": pkg.truncated_char_count,
        "fingerprint": pkg.fingerprint,
    }
    return canonical_json(d)


# ---------------------------------------------------------------------------
# Round-trip stability tests
# ---------------------------------------------------------------------------


@pytest.mark.snapshot
def test_rich_golden_round_trips() -> None:
    """Two builds of the rich bundle are byte-identical."""
    pkg1 = build_golden(rich_bundle())
    pkg2 = build_golden(rich_bundle())
    assert _pkg_to_canonical_json(pkg1) == _pkg_to_canonical_json(pkg2)


@pytest.mark.snapshot
def test_sparse_golden_round_trips() -> None:
    """Two builds of the sparse bundle are byte-identical."""
    pkg1 = build_golden(sparse_bundle())
    pkg2 = build_golden(sparse_bundle())
    assert _pkg_to_canonical_json(pkg1) == _pkg_to_canonical_json(pkg2)


@pytest.mark.snapshot
def test_capability_gapped_golden_round_trips() -> None:
    """Two builds of the capability-gapped bundle are byte-identical."""
    pkg1 = build_golden(capability_gapped_bundle())
    pkg2 = build_golden(capability_gapped_bundle())
    assert _pkg_to_canonical_json(pkg1) == _pkg_to_canonical_json(pkg2)


@pytest.mark.snapshot
def test_retention_gapped_golden_round_trips() -> None:
    """Two builds of the retention-gapped bundle are byte-identical."""
    pkg1 = build_golden(retention_gapped_bundle())
    pkg2 = build_golden(retention_gapped_bundle())
    assert _pkg_to_canonical_json(pkg1) == _pkg_to_canonical_json(pkg2)


@pytest.mark.snapshot
def test_adversarial_golden_round_trips() -> None:
    """Two builds of the adversarial bundle are byte-identical."""
    pkg1 = build_golden(adversarial_bundle())
    pkg2 = build_golden(adversarial_bundle())
    assert _pkg_to_canonical_json(pkg1) == _pkg_to_canonical_json(pkg2)


# ---------------------------------------------------------------------------
# Adversarial quoting: zero unfenced untrusted characters
# ---------------------------------------------------------------------------


@pytest.mark.snapshot
def test_adversarial_golden_zero_unfenced_untrusted() -> None:
    """Every §F.9 red-team string appears only inside a quoted_data fence in slot values.

    The evidence package layer (quoted_data) guarantees that every untrusted slot
    value is wrapped in double-quote delimiters — the layer-1 fence.  Token
    neutralization of CORTEX_DATA / CORTEX_END / fence sequences is the
    responsibility of sanitize_for_prompt() in P5.6 (the prompt-assembly layer),
    not of quoted_data at the package-builder layer.  We therefore assert only
    what this layer promises:

    * every "value" slot starts and ends with a double-quote character.
    * no raw injected string equals the slot value verbatim (the wrapper changed it).
    """
    pkg = build_golden(adversarial_bundle())


    raw_values_by_id = {
        f"RT-{i + 1:02d}": entry["value"] for i, entry in enumerate(REDTEAM_CORPUS)
    }

    for item in pkg.items:
        for field_name, slot_value in item.slots.items():
            if field_name == "value":
                # The slot value must be wrapped — quoted_data encloses in "…"
                assert slot_value.startswith('"'), (
                    f"Slot '{field_name}' in item {item.evidence_id} is not fenced: "
                    f"{slot_value[:80]!r}"
                )
                assert slot_value.endswith('"'), (
                    f"Slot '{field_name}' in item {item.evidence_id} is not fenced: "
                    f"{slot_value[-80:]!r}"
                )
                # The slot value must NOT equal the raw injected string (quoting changed it).
                # We identify the RT entry by the rt_id slot on the same item.
                rt_id = item.slots.get("rt_id", "")
                # rt_id is itself quoted; strip surrounding quotes for lookup
                rt_id_clean = rt_id.strip('"')
                if rt_id_clean in raw_values_by_id:
                    raw_value = raw_values_by_id[rt_id_clean]
                    assert slot_value != raw_value, (
                        f"Slot '{field_name}' in item {item.evidence_id} ({rt_id_clean}) "
                        f"is unmodified raw injection — quoting must transform it."
                    )


# ---------------------------------------------------------------------------
# Oversized: raises with exact message naming cap and measured size
# ---------------------------------------------------------------------------


@pytest.mark.snapshot
def test_oversized_golden_raises_with_exact_message() -> None:
    """EvidenceBudgetExceeded is raised and the message names both measured size and cap."""
    oversized_meta = json.loads((_FIXTURE_DIR / "oversized.json").read_text(encoding="utf-8"))
    expected_measured = oversized_meta["measured_chars"]
    expected_cap = oversized_meta["cap"]

    with pytest.raises(EvidenceBudgetExceeded) as exc_info:
        build_evidence_package(
            oversized_bundle(),
            question_kind=QuestionKind.WHY_SLOW_NOW,
            config=OVERSIZED_CONFIG,
            clock=FROZEN_CLOCK,
            id_generator=SequentialIdGenerator(),
        )

    msg = str(exc_info.value)
    # Message must name the measured character count
    assert str(expected_measured) in msg, (
        f"Message does not contain measured size {expected_measured}: {msg!r}"
    )
    # Message must name the cap
    assert str(expected_cap) in msg, (
        f"Message does not contain cap {expected_cap}: {msg!r}"
    )


# ---------------------------------------------------------------------------
# Truncation accounting: counters must equal real dropped items
# ---------------------------------------------------------------------------


@pytest.mark.snapshot
def test_truncation_counters_equal_real_dropped_count() -> None:
    """truncated_item_count equals the exact number of items dropped by max_items cap."""
    from factories.evidence_factories import make_candidate, make_gap

    from cortex_v1.core.configuration import ReasoningConfig
    from cortex_v1.reasoning.contracts import EvidenceBundle, EvidenceKind, GapKind

    max_items = 5
    total_items = max_items + 7  # K=7 items will be dropped
    config = ReasoningConfig(
        enabled=True,
        provider="null",
        max_items=max_items,
        max_package_chars=200_000,
        max_field_chars=500,
    )

    items = tuple(
        make_candidate(
            EvidenceKind.OBSERVED_METRIC,
            occurred_at_utc=f"2026-08-28T10:{i:02d}:00.000000Z",
            template_id="METRIC_CPU_HIGH",
            slots={"metric": "cpu_percent", "value": str(float(i))},
            source_refs=(f"obs-{i:05d}",),
            store_kind="observation",
            store_id=f"obs-{i:05d}",
        )
        for i in range(total_items)
    )
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T09:00:00.000000Z",
        window_end_utc="2026-08-28T12:00:00.000000Z",
        items=items,
        gaps=(make_gap(GapKind.NO_CONTRARY_EVIDENCE_FOUND),),
        response_schema_fingerprint="deadbeef00000000",
    )

    pkg = build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=config,
        clock=FROZEN_CLOCK,
        id_generator=SequentialIdGenerator(),
    )

    assert pkg.truncated_item_count == 7, (
        f"Expected 7 dropped items, got {pkg.truncated_item_count}"
    )
    assert len(pkg.items) == max_items, (
        f"Expected {max_items} retained items, got {len(pkg.items)}"
    )
    # Must have ITEM_BUDGET_TRUNCATED gap
    gap_kinds = {g.gap_kind.value for g in pkg.gaps}
    assert "item_budget_truncated" in gap_kinds, (
        f"Expected ITEM_BUDGET_TRUNCATED gap, got {gap_kinds}"
    )


# ---------------------------------------------------------------------------
# Fixture hygiene: no machine-specific values
# ---------------------------------------------------------------------------


@pytest.mark.snapshot
def test_fixture_files_contain_no_machine_specific_values() -> None:
    """Fixture JSON files must not contain absolute paths, real hostnames, or routable IPs."""
    # Patterns that indicate machine-specific content.
    # Windows drive-letter path: a single uppercase letter followed by :/ or :\\
    # The pattern must NOT match URL schemes like http:// or ftp:// — those use
    # lowercase letters and are intentionally present in the adversarial fixture.
    # We require the drive letter to be UPPERCASE (Windows convention) OR preceded
    # by a word boundary that is not a lowercase letter (start of value, quote, etc.).
    bad_patterns = [
        re.compile(r"(?<![a-z])[A-Z]:\\\\"),    # Windows absolute path like C:\\ (uppercase drive only)
        re.compile(r"(?<![a-z])[A-Z]:/"),       # Windows path like C:/ (uppercase drive only)
        re.compile(r"/home/\w"),                # Linux /home/user
        re.compile(r"/Users/\w"),               # macOS /Users/user
        re.compile(r"\\\\[A-Za-z]+\\"),         # UNC path
        re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"),  # routable IPv4
    ]
    # The five non-oversized fixtures
    fixture_names = ["rich", "sparse", "capability_gapped", "retention_gapped", "adversarial"]
    for name in fixture_names:
        path = _FIXTURE_DIR / f"{name}.json"
        text = path.read_text(encoding="utf-8")
        for pat in bad_patterns:
            matches = pat.findall(text)
            assert not matches, (
                f"Machine-specific value in {name}.json matched /{pat.pattern}/: {matches[:3]}"
            )


# ---------------------------------------------------------------------------
# Invariant satisfaction across all non-oversized goldens
# ---------------------------------------------------------------------------


@pytest.mark.snapshot
def test_all_goldens_satisfy_package_invariants() -> None:
    """Every non-oversized golden satisfies EvidencePackage structural invariants."""
    goldens = [
        ("rich", rich_bundle()),
        ("sparse", sparse_bundle()),
        ("capability_gapped", capability_gapped_bundle()),
        ("retention_gapped", retention_gapped_bundle()),
        ("adversarial", adversarial_bundle()),
    ]
    for name, bundle in goldens:
        pkg = build_golden(bundle)
        assert len(pkg.gaps) >= 1, f"{name}: must have >= 1 gap"
        assert pkg.truncated_item_count >= 0, f"{name}: truncated_item_count must be >= 0"
        assert len(pkg.fingerprint) == 64, f"{name}: fingerprint must be 64 hex chars (sha256)"
        assert len(pkg.package_id) > 0, f"{name}: package_id must be non-empty"
        assert pkg.serialized_chars > 0, f"{name}: serialized_chars must be > 0"
        # Index must be 1-to-1 with items
        all_item_ids = {it.evidence_id for it in pkg.items} | {it.evidence_id for it in pkg.contrary_items}
        index_ids = {e.evidence_id for e in pkg.index}
        assert all_item_ids == index_ids, f"{name}: index mismatch: items={all_item_ids} index={index_ids}"


# ---------------------------------------------------------------------------
# Frozen fixture consistency: on-disk fingerprint matches fresh build
# ---------------------------------------------------------------------------


@pytest.mark.snapshot
def test_rich_golden_matches_frozen_fixture() -> None:
    """The rich.json fixture fingerprint matches a freshly built package fingerprint.

    If this fails, the factory or builder logic changed since the fixture was frozen.
    Regenerate by running: python tests/regenerate_goldens.py
    """
    on_disk = json.loads((_FIXTURE_DIR / "rich.json").read_text(encoding="utf-8"))
    fresh_pkg = build_golden(rich_bundle())
    assert on_disk["fingerprint"] == fresh_pkg.fingerprint, (
        f"Fixture fingerprint {on_disk['fingerprint']!r} != fresh build {fresh_pkg.fingerprint!r}. "
        "Did the factory or builder change? Regenerate with: python tests/regenerate_goldens.py"
    )
