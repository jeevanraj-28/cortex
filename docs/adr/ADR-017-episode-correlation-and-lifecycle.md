# ADR-017: Episode Correlation and Lifecycle State Machine

- **Status**: Accepted
- **Date**: 2026-08-23
- **Context**: Cortex aggregates related events and detections into contextual "Episodes" to give operators structured units of understanding over time.

---

## 1. Decision

1. **Correlation by Identity, Never by Time Alone**:
   - Correlation keys (`scope_key`) are derived deterministically from structural identities (e.g. `process:pid:create_time`, `socket:addr:port`, `system:cpu`).
   - Episodes never merge merely because timestamps overlap. Merge requires demonstrable identity overlap.
2. **Lifecycle State Machine**:
   - States: `OPEN`, `EXTENDED`, `CLOSED`, `MERGED`, `DEGRADED`.
   - Episodes have bounded duration and inactivity timeouts.
   - Bounded open-episode map in memory.
3. **Daemon Restart Recovery**:
   - A daemon restart or crash force-closes all previously unclosed episodes as `DEGRADED` to preserve honest historical boundaries. No episode resumes across process boundaries.

---

## 2. Alternatives Considered and Rejected

1. **Time-Window Clustering (e.g. DBSCAN / time slicing)**: Rejected because time proximity frequently aggregates completely unrelated background tasks into false episodes.
2. **Graph / Community Detection**: Rejected due to non-deterministic cluster boundaries and lack of human-traceable explanations.
3. **Machine Learning / Heuristic Clustering**: Rejected because it produces unexplainable groupings without verifiable evidence links.
