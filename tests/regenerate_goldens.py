#!/usr/bin/env python
"""Regenerate golden fixtures under tests/fixtures/evidence/.

Run from the cortex-v1 project root:
    python tests/regenerate_goldens.py

Only regenerate when the factory or builder intentionally changes.
After regenerating, commit the updated JSON files.
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

sys.path.insert(0, "src")
sys.path.insert(0, "tests")

from factories.evidence_factories import (
    FROZEN_CLOCK,
    OVERSIZED_CONFIG,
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
from cortex_v1.reasoning.contracts import EvidenceBudgetExceeded, QuestionKind
from cortex_v1.reasoning.evidence import build_evidence_package


def pkg_to_dict(pkg) -> dict:  # type: ignore[no-untyped-def]
    return {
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


def main() -> None:
    out_dir = pathlib.Path("tests/fixtures/evidence")
    out_dir.mkdir(parents=True, exist_ok=True)

    goldens = [
        ("rich", rich_bundle),
        ("sparse", sparse_bundle),
        ("capability_gapped", capability_gapped_bundle),
        ("retention_gapped", retention_gapped_bundle),
        ("adversarial", adversarial_bundle),
    ]
    for name, factory in goldens:
        pkg = build_golden(factory())
        d = pkg_to_dict(pkg)
        out_path = out_dir / f"{name}.json"
        out_path.write_text(canonical_json(d), encoding="utf-8")
        print(f"  {name}.json: {out_path.stat().st_size} bytes, fingerprint={pkg.fingerprint[:16]}")

    # oversized: store expected exception metadata only
    try:
        build_evidence_package(
            oversized_bundle(),
            question_kind=QuestionKind.WHY_SLOW_NOW,
            config=OVERSIZED_CONFIG,
            clock=FROZEN_CLOCK,
            id_generator=SequentialIdGenerator(),
        )
        print("ERROR: EvidenceBudgetExceeded was not raised!")
        sys.exit(1)
    except EvidenceBudgetExceeded as exc:
        msg = str(exc)
        m = re.search(r"character size \((\d+)\)", msg)
        measured = int(m.group(1)) if m else -1
        meta = {
            "expected_exception": "EvidenceBudgetExceeded",
            "measured_chars": measured,
            "cap": OVERSIZED_CONFIG.max_package_chars,
            "error_message": msg,
        }
        out_path = out_dir / "oversized.json"
        out_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"  oversized.json: measured_chars={measured}, cap={OVERSIZED_CONFIG.max_package_chars}")

    print("Done. Commit the updated fixtures.")


if __name__ == "__main__":
    main()
