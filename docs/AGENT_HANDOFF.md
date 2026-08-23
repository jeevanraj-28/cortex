# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 3 (Memory: Episodes, Timeline & Replay)
- **Task**: P3.7 — Episode Persistence, Event and Detection Linkage, Restart Recovery `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **EpisodeRepository (`core/storage/repositories/episodes.py`)**:
   - `apply(change, now_utc)` writes or updates `episodes` table row, `episode_actors` rows, and updates `events.episode_id` / `detections.episode_id` within a single atomic `WriteUnit` transaction.
   - `build_restart_close_unit(...)` creates WriteUnit for restart recovery force-closures.
   - Merged episode rows are updated with `state='merged'`, `close_reason='merged'`, and `merged_into_episode_id`. Merged records are never deleted (audit trail preserved).
   - Parametrized SQL queries as module-level constants with `?` placeholders.

2. **close_orphaned_open_episodes (`core/episodes/recovery.py`)**:
   - At startup, queries SQLite DB for all episodes with `state='open'`.
   - Transitions each to `state='closed'`, `close_reason='process_restart'`, `completeness='degraded'`, and appends `"in-memory correlation state was lost at process restart"` to `missing_evidence_json`.
   - Idempotent across multiple invocation / restart loops.

3. **Exports**:
   - `EpisodeRepository` exported from `core/storage/repositories/__init__.py`.
   - `close_orphaned_open_episodes` exported from `core/episodes/__init__.py`.

---

## FILES CREATED
- `src/cortex_v1/core/storage/repositories/episodes.py`
- `src/cortex_v1/core/episodes/recovery.py`
- `tests/test_repo_episodes.py`
- `tests/test_episode_recovery.py`

## FILES MODIFIED
- `src/cortex_v1/core/storage/repositories/__init__.py` (exported `EpisodeRepository`)
- `src/cortex_v1/core/episodes/__init__.py` (exported `close_orphaned_open_episodes`)
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS
- mypy: PASS (84 source files)
- unit & coverage: PASS (422 passed, 89% cov)
- integration: PASS (5 passed)
- storage: PASS (61 passed)

---

## NEXT EXACT ATOMIC TASK
**P3.8 — Internal Timeline Query API: Keyset Pagination & Coverage Resolution**

**FILES I MAY TOUCH (P3.8):**
- `src/cortex_v1/core/timeline/contracts.py` [NEW]
- `src/cortex_v1/core/timeline/engine.py` [NEW]
- `src/cortex_v1/core/timeline/__init__.py` [MODIFY]
- `tests/test_timeline_query.py` [NEW]

**SPEC:** §F.12 in master prompt.
