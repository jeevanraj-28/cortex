# ADR-018: Retention, Compaction, and Evidence Integrity

- **Status**: Accepted
- **Date**: 2026-08-23
- **Context**: Bounded disk storage requires pruning old telemetry without compromising evidence trails or causing daemon stalls.

---

## 1. Decision

1. **Explicit Retention Classes and Cutoffs**:
   - Distinct retention horizons for raw observations (hours/days), events (days/weeks), and episodes/detections (months).
2. **Provenance Preservation & Non-Cascade Deletion**:
   - Evidence identifiers are not foreign keys with `ON DELETE CASCADE`.
   - When older raw observations or events are pruned, episode and detection evidence references remain recorded but mark resolution status as `UNAVAILABLE_PRUNED` when queried.
3. **Compaction Safety**:
   - Minimum row floors and per-pass batch bounds prevent long-running table locks during prune jobs.
   - Explicit WAL checkpoints are executed in bounded increments.

---

## 2. Alternatives Considered and Rejected

1. **Cascade Deleting Evidence Rows**: Rejected because destroying evidence rows breaks historical detection auditability.
2. **Unbounded Storage / No Retention**: Rejected due to eventual disk exhaustion and degradation.
3. **Full `VACUUM` on Pruning Cycles**: Rejected because `VACUUM` rewrites the whole DB file, locking operations and creating latency spikes.
