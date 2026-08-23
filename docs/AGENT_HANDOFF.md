# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 3 (Memory: Episodes, Timeline & Replay)
- **Task**: P3.10 — Self-Monitoring & Recursion Guard `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **Self-Metrics Adapter (`core/adapters/self_metrics.py`)**:
   - `PsutilSelfMetricsReader` and `MockSelfMetricsReader`.
   - Reads current process CPU, RSS, threads, and handles/open files with Windows permission fallbacks.
   - Unavailable metrics return `None` + explicit note, never fabricated as `0`.
   - Sole location in the codebase where self-metric psutil calls live.

2. **Selfmon Domain & Recursion Guard (`core/selfmon/`)**:
   - `SelfIdentity`: `pid`, `create_time_epoch`, and formatted identity string `pid:{pid}@{create_time:.6f}`.
   - `SelfMetricsSnapshot`: typed immutable snapshot including ADR-012 process metrics, storage state, and notes.
   - `RecursionGuard`: evaluates `is_self(actor_identity)` using full identity string, protecting against PID-reuse false positives, and records exact suppression counts.
   - `SelfMonCollector`: collects periodic snapshots with `min_interval` throttling, evaluates budget breaches as measured facts (never alerts), and produces `WriteUnit`s for `health_metrics`.

3. **Pipeline Recursion Guard Hook (`core/events/pipeline.py`)**:
   - Additive optional parameter `recursion_guard: RecursionGuard | None = None` in `EventPromotionPipeline`.
   - Filters self-process events immediately before publication, incrementing the suppression counter.

4. **AST Lint Isolation Test (`tests/test_lint_observers.py`)**:
   - Verifies `psutil` is strictly forbidden across all core non-adapter subsystems.

---

## FILES CREATED
- `src/cortex_v1/core/adapters/self_metrics.py`
- `src/cortex_v1/core/selfmon/contracts.py`
- `src/cortex_v1/core/selfmon/recursion_guard.py`
- `src/cortex_v1/core/selfmon/collector.py`
- `src/cortex_v1/core/selfmon/__init__.py`
- `tests/test_self_metrics_adapter.py`
- `tests/test_recursion_guard.py`
- `tests/test_selfmon_collector.py`
- `tests/test_pipeline_recursion_guard.py`

## FILES MODIFIED
- `src/cortex_v1/core/adapters/__init__.py`
- `src/cortex_v1/core/events/pipeline.py`
- `tests/test_lint_observers.py`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS
- mypy: PASS (94 source files)
- unit & coverage: PASS (464 passed, 88% cov)
- integration: PASS (5 passed)
- storage: PASS (82 passed)

---

## NEXT EXACT ATOMIC TASK
**P3.11 — Wiring, Operator CLI, Golden Scenarios (T1–T8), Crash Recovery, Docs & Exit Gate**

**FILES I MAY TOUCH (P3.11):**
- `src/cortex_v1/core/bootstrap.py` [MODIFY]
- `src/cortex_v1/cli.py` [MODIFY]
- `tests/test_cli_phase3.py` [NEW]
- `tests/test_crash_recovery.py` [NEW]
- `tests/golden/phase3/**` [NEW]
- `tests/test_golden_phase3.py` [NEW]
- `docs/USER_GUIDE.md` [MODIFY]
- `docs/ARCHITECTURE.md` [MODIFY]

**SPEC:** §F.15, §G, §H and P3.11 in master build prompt.
