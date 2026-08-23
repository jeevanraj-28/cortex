# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 4 (The Product Surface — v0.4.0)
- **Task**: P4.1 — Presentation Contracts & The Template Catalogue `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **Presentation Domain Contracts (`src/cortex_v1/presentation/contracts.py`)**:
   - `EpistemicLevel`: strict total ordering (`INSUFFICIENT < OBSERVED < CORRELATED < HYPOTHESIZED < CONCLUDED`).
   - `MissingReason`: 7 closed enum values with zero fabricated defaults.
   - `ReferenceResolution`: `RESOLVED` and `UNRESOLVED`.
   - `Quantity`: frozen dataclass enforcing `value xor missing_reason`, scale, unit, and non-empty `evidence_refs`.
   - `EvidenceChip`: one-interaction evidence handle with mandatory `unresolved_reason` when unresolved.
   - `Claim`: statement with level-specific invariant checks (`OBSERVED` >= 1 ref, `CORRELATED` >= 2 refs + relation, `HYPOTHESIZED` >= 2 refs + >= 1 alternative, `INSUFFICIENT` actor_label=None, `CONCLUDED` unreachable).
   - `CoverageBanner`: retained window range, clamped and partial coverage flags.
   - `Explanation`: structured assessment with >= 1 missing evidence, non-concluded ceiling, and totally ordered collections.
   - `PanelState`: 7 mandatory panel lifecycle states.

2. **Display Sanitization Pipeline (`src/cortex_v1/presentation/sanitize.py`)**:
   - `sanitize_display()`: rejects non-string, NFC-normalizes, strips C0/C1 and ANSI sequences, escapes Rich brackets (`\[`), strips bidi/private-use/zero-width chars, collapses whitespace, truncates by East-Asian cell width (2 cells for wide), and returns `(unprintable)` if empty.

3. **Quantity Formatting (`src/cortex_v1/presentation/formatting.py`)**:
   - `format_quantity()`: exact formatting for `pct`, `bytes`, `bytes_per_s`, `count`, `ms`, `seconds`, `duration`, `timestamp_abs`, `timestamp_rel`, and missing reason labels.

4. **Template Catalogue & Renderer (`src/cortex_v1/presentation/templates.py`)**:
   - `TemplateId` StrEnum and frozen `TEMPLATES` mapping for facts, correlations, recurrence, missing evidence, outcomes, alternatives, errors, and states.
   - `render_template()`: validates required and extra slots with length bounds.

5. **Language Discipline Guard (`tests/test_language_discipline_phase4.py`)**:
   - Automated regex word boundary test verifying zero forbidden causal/diagnostic words in template catalogue and presentation codebase.

---

## FILES CREATED
- `src/cortex_v1/presentation/contracts.py`
- `src/cortex_v1/presentation/sanitize.py`
- `src/cortex_v1/presentation/formatting.py`
- `src/cortex_v1/presentation/templates.py`
- `tests/test_presentation_contracts.py`
- `tests/test_templates.py`
- `tests/test_sanitize.py`
- `tests/test_language_discipline_phase4.py`

## FILES MODIFIED
- `src/cortex_v1/presentation/__init__.py`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS
- mypy: PASS (102 source files)
- unit & coverage: PASS (508 passed, 86% cov)
- integration: PASS (5 passed)
- storage: PASS (82 passed)

---

## NEXT TASK
- **P4.2 — The Deterministic Explanation Engine (`NullReasoner`) — Core `[NEXT]`**
  - Scope: `ExplanationScope` (`RangeScope`, `EpisodeScope`), fact extraction, integer-scored temporal correlation ($1 \le \text{score} \le 10$), lookback recurrence, missing-evidence derivation, and `Explanation` assembly in `presentation/explanation/`.
