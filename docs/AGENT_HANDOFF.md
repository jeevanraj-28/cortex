# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 3 (Memory: Episodes, Timeline & Replay)
- **Task**: P3.6 — Episode Engine `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **EpisodeConfig (`core/configuration.py`)** — additive frozen dataclass with 6 fields (all defaulted per §F.11):
   - `max_gap_seconds=120.0`, `max_duration_seconds=1800.0`, `terminal_grace_seconds=5.0`, `max_open_episodes=512`, `max_event_ids_per_episode=500`, `max_merge_depth=4`
   - `__post_init__` validations for all bounds.

2. **EpisodeEngine (`core/episodes/engine.py`)** — in-memory episode grouping with:
   - **Open / Extend**: first event opens, events within `max_gap_seconds` extend.
   - **Gap close**: event arriving after `max_gap_seconds` of silence closes the old episode (QUIESCENCE) and opens a new one.
   - **Max-duration split**: `MAX_DURATION` close + successor opened with `continues_from_episode_id` set.
   - **Actor-terminal grace**: PROCESS_EXITED starts a `terminal_grace_seconds` timer; ACTOR_TERMINAL fires on `tick()`.
   - **Capacity eviction**: when `len(_open) >= max_open_episodes`, oldest by `(last_activity_at_utc, episode_id)` is CAPACITY-closed with `Completeness.DEGRADED` and the change is returned in `ingest()`.
   - **Merge anti-rule**: ONLY shared `actor_identities` set overlap triggers merge eligibility. Time overlap alone never merges.
   - **PID-reuse protection**: actor identity always `pid:{pid}@{create_time:.6f}`.
   - **Deterministic total ordering**: all sorts end in `episode_id` (UUID string).
   - **Counters**: `episodes_opened`, `episodes_closed_by_quiescence`, `episodes_closed_by_max_duration`, `episodes_closed_by_actor_terminal`, `episodes_closed_by_capacity`, `episodes_merged`, `merge_depth_exceeded`.

3. **generate_summary (`core/episodes/summary.py`)** — pure template, zero causal vocabulary, always ≤ 200 chars, deterministic.

4. **episodes/__init__.py** — updated to export all P3.5 + P3.6 symbols.

---

## FILES CREATED
- `src/cortex_v1/core/episodes/engine.py`
- `src/cortex_v1/core/episodes/summary.py`
- `tests/test_episode_engine.py`
- `tests/test_episode_merge.py`
- `tests/test_episode_summary.py`

## FILES MODIFIED
- `src/cortex_v1/core/configuration.py` (additive `EpisodeConfig`)
- `src/cortex_v1/core/episodes/__init__.py` (new exports)
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS · mypy: PASS (82 source files) · unit: PASS (409 passed, 88% cov) · integration: PASS (5 passed) · storage: PASS (50 passed)

---

## NEXT EXACT ATOMIC TASK
P3.7 — Episode Persistence, Event and Detection Linkage, Restart Recovery

**FILES I MAY TOUCH (P3.7):**
- `src/cortex_v1/core/storage/repositories/episodes.py` [NEW]
- `src/cortex_v1/core/episodes/recovery.py` [NEW]
- `tests/test_repo_episodes.py` [NEW]
- `tests/test_episode_recovery.py` [NEW]

**SPEC:** §F.7.6 and §F.11.6.
