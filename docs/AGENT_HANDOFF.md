# Cortex Agent Handoff

## CURRENT PHASE / TASK
- **Phase**: Phase 2 (Event Backbone & Detection)
- **Task**: P2.3 — Observation → Event Promotion Pipeline `[COMPLETED]`

---

## WHAT WAS IMPLEMENTED
1. **ObservationScheduler Extension** (`core/scheduler.py`): Additive `ObservationSink` Protocol and optional global `result_sink` constructor parameter, preserving 100% backward compatibility with per-registration sinks and existing Phase 1 tests.
2. **MetricSeriesBuffer** (`core/events/metric_series.py`): Bounded key-partitioned metric time-series ring buffer with LRU key eviction and FIFO sample eviction.
3. **Sample Promoters** (`core/events/promoters/`):
   - `CpuPromoter`: 2-state hysteresis machine emitting `CPU_THRESHOLD_CROSSED`.
   - `MemoryPromoter`: available-bytes percentage pressure level derivation emitting `MEMORY_PRESSURE_CHANGED`.
   - `ProcessPromoter`: `(pid, create_time_epoch)` tracking, PID reuse handling, `PROCESS_STARTED` and `PROCESS_EXITED` with `NOT_OBSERVABLE` exit codes.
   - `NetworkPromoter`: active connection tracking and NIC counter reset detection emitting `NETWORK_CONNECTION_OPENED/CLOSED`.
   - `DiskPromoter`: volume rate calculation over actual elapsed monotonic intervals emitting `DISK_ACTIVITY_CHANGED`.
4. **EventPromotionPipeline** (`core/events/pipeline.py`): Implements `ObservationSink`, routes results to promoters, maintains `MetricSeriesBuffer`, and publishes to `EventBus`.

---

## FILES CREATED
- `src/cortex_v1/core/events/metric_series.py`
- `src/cortex_v1/core/events/pipeline.py`
- `src/cortex_v1/core/events/promoters/__init__.py`
- `src/cortex_v1/core/events/promoters/base.py`
- `src/cortex_v1/core/events/promoters/cpu.py`
- `src/cortex_v1/core/events/promoters/disk.py`
- `src/cortex_v1/core/events/promoters/memory.py`
- `src/cortex_v1/core/events/promoters/network.py`
- `src/cortex_v1/core/events/promoters/process.py`
- `tests/test_metric_series.py`
- `tests/test_pipeline.py`
- `tests/test_promoters_all.py`
- `tests/test_scheduler_result_sink.py`

## FILES MODIFIED
- `src/cortex_v1/core/scheduler.py` — added `ObservationSink` protocol and optional `result_sink` param
- `src/cortex_v1/core/events/__init__.py` — updated exports
- `docs/IMPLEMENTATION_PLAN.md` — marked P2.3 `[COMPLETED]`, P2.4 `[NEXT]`
- `docs/IMPLEMENTATION_STATUS.md` — added P2.3 section
- `docs/AGENT_HANDOFF.md` — this file

---

## GATE STATUS
- ruff: PASS · mypy: PASS · unit: PASS (224 passed, 87% cov) · integration: PASS (5 passed)
- Baseline delta: 31 tests added, coverage 88% → 87% (across 41 source files)

---

## KNOWN LIMITATIONS
- Detections and rules are not evaluated in P2.3 (scheduled for P2.4 and P2.5).
- SQLite persistence of events and timeline queries are out of scope for Phase 2 (Phase 3).

---

## NEXT EXACT ATOMIC TASK
P2.4 — Detection Contracts + Engine + Evidence Window
