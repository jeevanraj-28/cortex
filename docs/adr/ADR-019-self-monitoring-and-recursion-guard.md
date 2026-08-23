# ADR-019: Self-Monitoring and Recursion Guard

- **Status**: Accepted
- **Date**: 2026-08-23
- **Context**: Cortex must observe its own memory, CPU, and storage footprint without triggering detection loops on its own activity.

---

## 1. Decision

1. **Process Identity Registration**:
   - Cortex registers its own process identifier (`pid` and `create_time_epoch`) upon startup.
2. **Early Pipeline Filtering (`RecursionGuard`)**:
   - Filtered at the promotion pipeline stage immediately before event publishing.
   - Self-telemetry events are counted (`self_events_suppressed`) and isolated, never entering the event bus or sliding detection window.
3. **Dedicated Self-Monitoring Subsystem**:
   - Self-health metrics are recorded directly into the storage repository without circulating through observer queues.

---

## 2. Alternatives Considered and Rejected

1. **Filtering Inside Detectors**: Rejected because self-events would already occupy bus bandwidth and pollute subscriber queues.
2. **No Self-Monitoring**: Rejected because Cortex would be blind to its own resource budgets and leaks.
