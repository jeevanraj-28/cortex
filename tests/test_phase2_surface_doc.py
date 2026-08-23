"""Guard test ensuring docs/PHASE2_SURFACE.md remains strictly up-to-date with all Phase 2 public exports."""
from __future__ import annotations

import pathlib

import cortex_v1.core.detection as detection_pkg
import cortex_v1.core.events as events_pkg


def test_every_public_phase2_symbol_is_documented() -> None:
    doc_path = pathlib.Path(__file__).parent.parent / "docs" / "PHASE2_SURFACE.md"
    assert doc_path.exists(), "docs/PHASE2_SURFACE.md not found!"

    doc_text = doc_path.read_text(encoding="utf-8")

    all_symbols = [
        *getattr(events_pkg, "__all__", []),
        *getattr(detection_pkg, "__all__", []),
    ]
    assert len(all_symbols) > 0, "No public Phase 2 symbols found in __all__ exports!"

    missing: list[str] = []
    for symbol in all_symbols:
        if symbol not in doc_text:
            missing.append(symbol)

    assert not missing, (
        f"docs/PHASE2_SURFACE.md is missing documentation for {len(missing)} Phase 2 symbols:\n"
        + "\n".join(missing)
    )
