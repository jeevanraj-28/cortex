"""Verification tests for docs/PHASE3_SURFACE.md.

Ensures every documented symbol is importable and has not suffered silent drift.
"""
from __future__ import annotations

import importlib
import re
from pathlib import Path


def test_every_documented_symbol_is_importable() -> None:
    doc_path = Path(__file__).resolve().parent.parent / "docs" / "PHASE3_SURFACE.md"
    assert doc_path.exists(), "docs/PHASE3_SURFACE.md must exist"

    content = doc_path.read_text(encoding="utf-8")
    # Match patterns like `src/cortex_v1/core/contracts.py:18` `class ObservationStatus...`
    pattern = re.compile(r"`src/([^`:]+):(\d+)`\s+`([^`]+)`")
    matches = pattern.findall(content)
    assert len(matches) > 0, "Expected symbol declarations in PHASE3_SURFACE.md"

    checked_symbols = 0
    for rel_path, line_no, signature in matches:
        # Convert path to module name: cortex_v1/core/contracts.py -> cortex_v1.core.contracts
        mod_rel = rel_path.removesuffix(".py").replace("/", ".").replace("\\", ".")
        mod = importlib.import_module(mod_rel)

        # Extract symbol name: e.g. "class ObservationStatus(StrEnum)" -> "ObservationStatus"
        # or "class ObservationResult[T]:" -> "ObservationResult"
        # or "TimelineEngine.what_happened"
        sig_clean = signature.strip()
        if sig_clean.startswith("class "):
            sym_name = sig_clean[len("class "):].split("(")[0].split(":")[0].split("[")[0].strip()
        else:
            sym_name = sig_clean.split("(")[0].split(":")[0].strip()

        if "." in sym_name:
            parent_cls, method_name = sym_name.split(".", 1)
            cls_obj = getattr(mod, parent_cls, None)
            assert cls_obj is not None, f"Could not find {parent_cls} in {mod_rel}"
            assert hasattr(cls_obj, method_name), f"Could not find {method_name} on {parent_cls}"
        else:
            assert hasattr(mod, sym_name), f"Could not find {sym_name} in {mod_rel}"
        checked_symbols += 1

    assert checked_symbols >= 20, f"Expected at least 20 verified symbols, got {checked_symbols}"
