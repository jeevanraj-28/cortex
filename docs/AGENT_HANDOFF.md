# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 4 (The Product Surface — v0.4.0)
- **Task**: P4.3 — Epistemic Policy Engine, Rubric & Degradation `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **Confidence Rubric Scoring (`src/cortex_v1/presentation/epistemics.py`)**:
   - 5 integer sub-scores (0..3 each) summing to 0..15: `evidence_breadth`, `temporal_tightness`, `recurrence`, `coverage_completeness`, `capability_completeness`.
   - Ordinal confidence bands: `none` (0–3), `low` (4–7), `medium` (8–11), `high` (12–15).
   - Zero percentage, float, or ratio confidence values anywhere in output.

2. **Hard Caps Table (`src/cortex_v1/presentation/epistemics.py`)**:
   - `CAP_NO_ATTRIBUTION`: any core fact lacking actor attribution caps level to <= CORRELATED and band to <= low.
   - `CAP_CAPABILITY`: unavailable capability caps band to <= low.
   - `CAP_COVERAGE`: partial or clamped coverage caps band to <= medium.
   - `CAP_SINGLE_SOURCE`: single evidence source kind caps level to <= OBSERVED.
   - `CAP_NO_ALTERNATIVE`: unstated alternatives caps HYPOTHESIZED to CORRELATED.
   - `CAP_TRUNCATED`: > 10% event truncation caps band to <= low.
   - `CAP_RECURRENCE_UNKNOWN`: unknown recurrence caps band to <= medium.
   - `CAP_CONCLUSION_FORBIDDEN`: rejects CONCLUDED outcome with ValueError.

3. **Downgrade-Only Policy Application**:
   - `apply_policy()`: enforces that policy application can only lower or keep level and confidence band, never raise.
   - Invariant: score <= 3 or band NONE forces level INSUFFICIENT and strips all actor labels from claims.

4. **NullReasoner Policy Integration (`src/cortex_v1/presentation/explanation/engine.py`)**:
   - Integrated `PolicyContext` construction and `apply_policy()` directly into `NullReasonerEngine.explain_candidates()`.

---

## FILES CREATED
- `src/cortex_v1/presentation/epistemics.py`
- `tests/test_epistemics.py`

## FILES MODIFIED
- `src/cortex_v1/presentation/__init__.py`
- `src/cortex_v1/presentation/explanation/engine.py`
- `tests/test_rollup.py`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS
- mypy: PASS (110 source files)
- unit & coverage: PASS (536 passed, 86% cov)
- integration: PASS (5 passed)
- storage: PASS (82 passed)

---

## NEXT TASK
- **P4.4 — Explanation Golden Fixtures & Scenario U1 (The Constitution Test) `[NEXT]`**
  - Scope: Golden fixtures (U1–U4, U7) under `tests/golden/phase4/`, asserting `INSUFFICIENT_EVIDENCE` for unattributed CPU spikes (naming no cause/actor), epistemic badges, and byte-frozen output.
