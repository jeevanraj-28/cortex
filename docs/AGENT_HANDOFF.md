# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 4 (The Product Surface — v0.4.0)
- **Task**: P4.2 — The Deterministic Explanation Engine (`NullReasoner`) — Core `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **Scope Validation & Clamping (`src/cortex_v1/presentation/explanation/scope.py`)**:
   - `RangeScope` & `EpisodeScope`: validates `to_utc > from_utc`, limits duration to `max_range_seconds`, clamps to retained storage window, and sets `CoverageBanner.clamped` and `partial`.

2. **Fact Extraction & Total Ordering (`src/cortex_v1/presentation/explanation/facts.py`)**:
   - `extract_facts()`: emits `Claim` at `EpistemicLevel.OBSERVED` across 7 fixed categories, ordered by `(category ASC, occurred_at_utc ASC, item_id ASC)`. Tracks missing attribution for CPU/metric events.

3. **Integer-Scored Correlation (`src/cortex_v1/presentation/explanation/correlation.py`)**:
   - `score_correlation_pair()` & `correlate_facts()`: integer points (0..12) based on actor identity (pid + start time) or resource identity, temporal proximity (<=2s -> 3, <=10s -> 2, <=60s -> 1), direction clarity, recurrence, and data quality. Time proximity alone never correlates.
   - Deterministic `correlation_id` via UUID5.
   - Total ordering: `(score DESC, first_seen_utc ASC, correlation_id ASC)`.

4. **Three-Valued Recurrence Evaluation (`src/cortex_v1/presentation/explanation/recurrence.py`)**:
   - `evaluate_recurrence()`: returns `R_SEEN_BEFORE` (count >= 1), `R_NOT_SEEN_IN_WINDOW` (0 found, window covers lookback), or `R_UNKNOWN_NOT_RETAINED` (0 found, window inadequate).

5. **Missing Evidence Derivation (`src/cortex_v1/presentation/explanation/missing.py`)**:
   - `derive_missing_evidence()`: systematic derivation from unavailable capabilities, missing attribution, pruned references, coverage clamping, truncation, and sampling resolution. Emits `M_NONE_IDENTIFIED_BY_DESIGN` fallback.

6. **NullReasoner Engine (`src/cortex_v1/presentation/explanation/engine.py`)**:
   - `NullReasonerEngine`: pure function of `(scope, candidates, earliest_retained, latest_retained, similar_count, now_utc)`. Performs zero writes, zero live adapter calls, and zero bus publishes.

---

## FILES CREATED
- `src/cortex_v1/presentation/explanation/__init__.py`
- `src/cortex_v1/presentation/explanation/scope.py`
- `src/cortex_v1/presentation/explanation/facts.py`
- `src/cortex_v1/presentation/explanation/correlation.py`
- `src/cortex_v1/presentation/explanation/recurrence.py`
- `src/cortex_v1/presentation/explanation/missing.py`
- `src/cortex_v1/presentation/explanation/engine.py`
- `tests/test_explanation_scope.py`
- `tests/test_explanation_facts.py`
- `tests/test_explanation_correlation.py`
- `tests/test_explanation_recurrence.py`
- `tests/test_explanation_engine.py`

## FILES MODIFIED
- `src/cortex_v1/presentation/templates.py`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS
- mypy: PASS (109 source files)
- unit & coverage: PASS (526 passed, 86% cov)
- integration: PASS (5 passed)
- storage: PASS (82 passed)

---

## NEXT TASK
- **P4.3 — Epistemic Policy Engine, Rubric & Degradation `[NEXT]`**
  - Scope: `src/cortex_v1/presentation/epistemics.py` (5 sub-score rubric $0..15$, hard caps, downgrade-only invariant, `CONCLUDED` unreachable guard, and `INSUFFICIENT_EVIDENCE` fallback).
