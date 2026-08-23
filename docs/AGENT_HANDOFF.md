# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 3 (Memory: Episodes, Timeline & Replay)
- **Task**: P3.8 — Internal Timeline Query API `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **Contracts (`core/timeline/contracts.py`)**:
   - `RetentionCoverage`: `earliest_retained_utc`, `latest_retained_utc`, `requested_from_utc`, `requested_to_utc`, `fully_covered`, `uncovered_reason`. Mandatory on all pages.
   - `TimelineItem`: unified timeline model for events and detections with deterministic UTC timestamps.
   - `TimelinePage`: keyset-paginated container with `items`, `coverage`, `next_cursor`, `total_estimated`.
   - `EpisodeSimilarity`: integer score (0..100) and `EpisodeSimilarityBand` (`weak`, `moderate`, `strong`).
   - `RecurrenceAnswer`: three-valued recurrence model (`yes`, `no_within_retention`, `unknown_insufficient_coverage`).
   - `InvalidCursorError`: raised on malformed or mismatched cursor fingerprints.

2. **Keyset Cursors (`core/timeline/cursors.py`)**:
   - `encode_cursor`: base64-encoded `{"k": [occurred_at_utc, item_id], "q": query_fingerprint}`.
   - `decode_cursor`: validates query fingerprint match, parses timestamp and ID, contains no raw database rowids.

3. **Similarity Scoring (`core/timeline/similarity.py`)**:
   - `calculate_episode_similarity`: integer-only score calculation (+40 primary actor, +0..25 event types Jaccard, +0..20 detection rules, +15 duration bucket). Deterministic tie-breaking by `episode_id ASC`.

4. **TimelineEngine (`core/timeline/queries.py`)**:
   - `what_happened(from_utc, to_utc, *, actor=None, event_type=None, limit=100, cursor=None)`
   - `what_changed_before(anchor_utc, *, lookback_seconds=3600.0, limit=100, cursor=None)`
   - `activity_for_actor(actor_identity, from_utc, to_utc, *, limit=100, cursor=None)` (full identity filter)
   - `similar_episodes(episode_id, *, limit=10)`
   - `has_happened_before(rule_id, scope_key, *, before_utc)` (three-valued honest recurrence resolution)

5. **Exports (`core/timeline/__init__.py`)**:
   - All models, functions, and `TimelineEngine` exported.

---

## FILES CREATED
- `src/cortex_v1/core/timeline/contracts.py`
- `src/cortex_v1/core/timeline/cursors.py`
- `src/cortex_v1/core/timeline/similarity.py`
- `src/cortex_v1/core/timeline/queries.py`
- `tests/test_timeline_query.py`

## FILES MODIFIED
- `src/cortex_v1/core/timeline/__init__.py`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/AGENT_HANDOFF.md`

---

## GATE STATUS
- ruff: PASS
- mypy: PASS (88 source files)
- unit & coverage: PASS (437 passed, 88% cov)
- integration: PASS (5 passed)
- storage: PASS (72 passed)

---

## NEXT EXACT ATOMIC TASK
**P3.9 — Deterministic Replay Harness Over Stored Evidence**

**FILES I MAY TOUCH (P3.9):**
- `src/cortex_v1/core/timeline/replay.py` [NEW]
- `src/cortex_v1/core/timeline/__init__.py` [MODIFY]
- `tests/test_stored_evidence_replay.py` [NEW]

**SPEC:** §F.13 in master build prompt.
