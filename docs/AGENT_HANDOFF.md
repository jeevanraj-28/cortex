# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 3 (Memory: Episodes, Timeline & Replay)
- **Task**: P3.5 — Episode Contracts & Correlation Keys `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **Episode Contracts (`core/episodes/contracts.py`)**:
   - Enums: `EpisodeState` (`OPEN`, `CLOSED`, `TIMED_OUT`, `MERGED`), `EpisodeCloseReason` (`QUIESCENCE`, `MAX_DURATION`, `ACTOR_TERMINAL`, `MERGED`, `CAPACITY`, `PROCESS_RESTART`, `SHUTDOWN`), `CorrelationKind` (`ACTOR`, `RESOURCE`, `SYSTEM`).
   - `CorrelationKey`: Dataclass with `kind: CorrelationKind` and `identity: str`, `as_text() -> f"{kind.value}:{identity}"`.
   - `Episode`: Immutable dataclass with rigorous `__post_init__` validation:
     - Invariant: `len(missing_evidence) >= 1` (sampling observers cannot claim omniscience).
     - Strict lifecycle states and close reason requirements (`OPEN`, `CLOSED`, `TIMED_OUT`, `MERGED`).
     - Exact `event_count >= len(event_ids)` and `detection_count >= len(detection_ids)`.
     - Deterministic actor sorting by `(kind.value, identity)`.
     - Strict timezone-aware UTC datetime validation and chronological bounds.
     - Summary character limit $\le 200$.
2. **Correlation Key Derivation (`core/episodes/correlation.py`)**:
   - `derive_correlation_key(event: Event) -> CorrelationKey`:
     - Maps all 7 `EventType` variants deterministically based strictly on identity without inspecting timestamps.
     - Process identity includes `create_time_epoch` to guarantee collision immunity against Windows PID reuse.
     - Fallback attribution on network events gracefully falls back to resource key.
3. **Episodes Package Exports (`core/episodes/__init__.py`)**:
   - Exported `EpisodeState`, `EpisodeCloseReason`, `CorrelationKind`, `CorrelationKey`, `Episode`, `derive_correlation_key`.

---

## FILES CREATED
- `src/cortex_v1/core/episodes/contracts.py`
- `src/cortex_v1/core/episodes/correlation.py`
- `tests/test_episode_contracts.py`
- `tests/test_episode_correlation.py`

## FILES MODIFIED
- `src/cortex_v1/core/episodes/__init__.py` (exported P3.5 symbols)
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS · mypy: PASS (80 source files) · unit: PASS (382 passed, 88% cov) · integration: PASS (5 passed) · storage: PASS (50 passed)
- Total tests collected: 387 (382 unit/e2e/storage, 5 integration).

---

## NEXT EXACT ATOMIC TASK
P3.6 — Episode Engine: Merge, Timeout, Restart Recovery, Capacity & Linkage Repository
