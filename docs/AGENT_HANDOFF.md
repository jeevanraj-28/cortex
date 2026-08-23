# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 3 (Memory: Episodes, Timeline & Replay)
- **Task**: P3.4 — Retention, Rollup, Compaction & Evidence Integrity Guards `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **Retention Configuration (`RetentionConfig`)**:
   - `src/cortex_v1/core/configuration.py`: Additive `RetentionConfig` dataclass with monotonicity validation (`observation_payload_retention <= observation_retention <= event_retention <= detection_retention <= episode_retention`), attached to `AppConfiguration.retention`.
2. **Schema Migration 0002 (`observation_rollups`)**:
   - `src/cortex_v1/core/storage/migrations/0002_observation_rollups.sql`: DDL for `observation_rollups` table and composite index `idx_rollups_observer_metric`.
3. **Retention Pruner (`RetentionPruner`)**:
   - `src/cortex_v1/core/storage/retention.py`: Implements retention rules R1–R6:
     - R1: Explicit foreign reference guards in WHERE clauses (e.g. unreferenced observations/events/episodes only).
     - R2: Cross-class dangling auditability (`ResolutionReason.PRUNED_BY_RETENTION`).
     - R3: Exact metrics logged to `health_metrics` (`deleted_rows_{table}`).
     - R4: Row floors per table (`retention_floor_rows`).
     - R5: Per-pass delete bounds (`max_deletes_per_pass`).
     - R6: Fixed deterministic pass order (`health_metrics` -> `episodes` -> `detections` -> `events` -> `observation_payloads` -> `observations`).
4. **Observation Rollup Manager (`ObservationRollupManager`)**:
   - `src/cortex_v1/core/storage/rollup.py`: Folds raw observation payloads into bucketed aggregated statistics (`sample_count`, `available_count`, `min`, `max`, `sum`), strictly preserving missing values (`available_count = 0`, `NULL` aggregates).
5. **Compaction Manager (`CompactionManager`)**:
   - `src/cortex_v1/core/storage/compaction.py`: Runs bounded explicit maintenance compaction via `PRAGMA incremental_vacuum` or `VACUUM`, reporting pre/post file sizes and execution durations.

---

## FILES CREATED
- `src/cortex_v1/core/storage/migrations/0002_observation_rollups.sql`
- `src/cortex_v1/core/storage/retention.py`
- `src/cortex_v1/core/storage/rollup.py`
- `src/cortex_v1/core/storage/compaction.py`
- `tests/test_retention.py`
- `tests/test_rollup.py`
- `tests/test_compaction.py`

## FILES MODIFIED
- `src/cortex_v1/core/configuration.py` (added `RetentionConfig`)
- `src/cortex_v1/core/storage/engine.py` (added `execute_write_sync`, `config`, `writer`, `db_path` properties)
- `src/cortex_v1/core/storage/__init__.py` (exported P3.4 symbols)
- `tests/test_storage_schema.py` (added `observation_rollups` to expected tables and indexes)
- `tests/test_storage_migrator.py` (updated applied migrations assertion to `(1, 2)`)
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS · mypy: PASS (78 source files) · unit: PASS (362 passed, 89% cov) · integration: PASS (5 passed) · storage: PASS (50 passed)
- Total tests collected: 367 (362 unit/e2e/storage, 5 integration).

---

## NEXT EXACT ATOMIC TASK
P3.5 — Episode contracts, correlation keys & the episode state machine
