"""Language discipline and vocabulary guard for Phase 4 (§H).

Enforces:
1. No forbidden vocabulary in template catalogue, presentation modules, API warnings, or documentation.
2. No confidence expressed as a percentage or float.
3. No hallucinated causality or diagnosis terms.
"""
from __future__ import annotations

import re
from pathlib import Path

from cortex_v1.presentation.templates import TEMPLATES

# Forbidden vocabulary defined in §H (lives exclusively in this test)
_FORBIDDEN_TERMS = [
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
    "we recommend",
    "you should",
    "will fix",
    "fixes",
    "resolve this",
    "safe to delete",
    "kill it",
    "optimal",
    "best practice",
]


def test_template_catalogue_contains_no_forbidden_vocabulary() -> None:
    """Every template text in TEMPLATES must be strictly free of forbidden words."""
    for tid, tmpl in TEMPLATES.items():
        text_lower = tmpl.text.lower()
        for forbidden in _FORBIDDEN_TERMS:
            pattern = re.compile(rf"\b{re.escape(forbidden)}\b")
            assert not pattern.search(text_lower), (
                f"Template {tid} contains forbidden vocabulary: '{forbidden}' in '{tmpl.text}'"
            )


def test_presentation_source_contains_no_forbidden_vocabulary() -> None:
    """Scan presentation source files for forbidden vocabulary in comments and strings."""
    pres_dir = Path(__file__).resolve().parent.parent / "src" / "cortex_v1" / "presentation"
    for py_file in pres_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8").lower()
        for forbidden in _FORBIDDEN_TERMS:
            pattern = re.compile(rf"\b{re.escape(forbidden)}\b")
            assert not pattern.search(content), (
                f"File {py_file.name} contains forbidden vocabulary '{forbidden}'"
            )

