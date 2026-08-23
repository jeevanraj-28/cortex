# Cortex Implementation Status

Facts-only status record of all implemented components, verification test results, and live-Windows diagnostics.

---

## Phase 2 — Event Backbone & Detection

### P2.0 — Baseline Verification & Phase 2 Scaffolding `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Events Package** | SCAFFOLDED | `src/cortex_v1/core/events/__init__.py` | `tests/test_imports.py` (auto-discovered) |
| **Detection Package** | SCAFFOLDED | `src/cortex_v1/core/detection/__init__.py` | `tests/test_imports.py` (auto-discovered) |
| **ADR-014 Bus Overflow** | WRITTEN | `docs/adr/ADR-014-event-bus-overflow-policy.md` | — |
| **ADR-015 Confidence & Language** | WRITTEN | `docs/adr/ADR-015-detection-confidence-and-language.md` | — |

#### Baseline Numbers (reference for all subsequent sessions)
- **Tests**: 143 passed, 5 deselected (integration)
- **Coverage**: 86% (1715 stmts, 241 miss)
- **Source files**: 26
- **Modules auto-discovered**: 25 (up from 23 — added `events` + `detection`)

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 26 source files
pytest -q --cov=cortex_v1 → 143 passed, 5 deselected in 10.95s, 86% coverage
pytest -m integration -v  → 5 passed, 143 deselected in 8.09s
```

### P2.1 — Event Envelope, Typed Payloads, Canonical Serialization, Deterministic IDs `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Event Envelope** | IMPLEMENTED | `src/cortex_v1/core/events/envelope.py` | `tests/test_event_envelope.py` |
| **Typed Payloads** | IMPLEMENTED | `src/cortex_v1/core/events/payloads.py` | `tests/test_event_serialization.py` |
| **Canonical Serialization** | IMPLEMENTED | `src/cortex_v1/core/events/serialization.py` | `tests/test_event_serialization.py` |
| **Deterministic IDs** | IMPLEMENTED | `src/cortex_v1/core/events/ids.py` | `tests/test_event_ids.py` |
| **Events Package Exports** | UPDATED | `src/cortex_v1/core/events/__init__.py` | `tests/test_imports.py` |

#### Key facts
- 7 EventTypes with typed payloads, 3 registries (lanes, versions, payload types) — parametrized test proves completeness
- 10 `__post_init__` invariants on Event including provenance, lane/schema/payload registry match, NaN/inf rejection
- UUID5 IDs over fixed namespace for replay determinism; Sequential IDs for test doubles
- canonical_json: sorted keys, no whitespace, set → TypeError, datetime → ISO with Z suffix

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 30 source files
pytest -q --cov=cortex_v1 → 171 passed, 5 deselected in 13.72s, 88% coverage
pytest -m integration -v  → 5 passed, 171 deselected in 8.75s
```

### P2.2 — Bounded Two-Lane Event Bus with Subscriber Isolation `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **EventBus** | IMPLEMENTED | `src/cortex_v1/core/events/bus.py` | `tests/test_event_bus.py` |
| **SubscriberQueue** | IMPLEMENTED | `src/cortex_v1/core/events/subscriber_queue.py` | `tests/test_subscriber_queue.py` |
| **Events Package Exports** | UPDATED | `src/cortex_v1/core/events/__init__.py` | `tests/test_imports.py` |

#### Key facts
- Bounded two-lane bus: CRITICAL lane applies bounded backpressure (up to 2.0s timeout) then quarantines; METRIC lane coalesces by key then drops oldest.
- Per-subscriber queue (`SubscriberQueue`) with capacity enforcement, high-water tracking, and consumer worker tasks.
- Complete observable statistics with `BusStatsSnapshot`; tested reconciliation invariant: `published = delivered + coalesced + dropped + in_queue`.
- Subscriber isolation: raising handlers caught and quarantined after N consecutive failures without affecting other subscribers or publisher.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 32 source files
pytest -q --cov=cortex_v1 → 193 passed, 5 deselected in 12.01s, 88% coverage
pytest -m integration -v  → 5 passed, 193 deselected in 8.82s
```

### P2.3 — Observation → Event Promotion Pipeline `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Scheduler Extension** | EXTENDED | `src/cortex_v1/core/scheduler.py` | `tests/test_scheduler_result_sink.py` |
| **MetricSeriesBuffer** | IMPLEMENTED | `src/cortex_v1/core/events/metric_series.py` | `tests/test_metric_series.py` |
| **Promoter Base Protocol** | IMPLEMENTED | `src/cortex_v1/core/events/promoters/base.py` | `tests/test_promoters_all.py` |
| **CPU Promoter** | IMPLEMENTED | `src/cortex_v1/core/events/promoters/cpu.py` | `tests/test_promoters_all.py` |
| **Memory Promoter** | IMPLEMENTED | `src/cortex_v1/core/events/promoters/memory.py` | `tests/test_promoters_all.py` |
| **Process Promoter** | IMPLEMENTED | `src/cortex_v1/core/events/promoters/process.py` | `tests/test_promoters_all.py` |
| **Network Promoter** | IMPLEMENTED | `src/cortex_v1/core/events/promoters/network.py` | `tests/test_promoters_all.py` |
| **Disk Promoter** | IMPLEMENTED | `src/cortex_v1/core/events/promoters/disk.py` | `tests/test_promoters_all.py` |
| **Promotion Pipeline** | IMPLEMENTED | `src/cortex_v1/core/events/pipeline.py` | `tests/test_pipeline.py` |
| **Events Package Exports** | UPDATED | `src/cortex_v1/core/events/__init__.py` | `tests/test_imports.py` |

#### Key facts
- All 5 domain promoters turn `ObservationResult[T]` snapshots into versioned, typed, immutable `Event[T]` envelopes.
- Universal promoter rules: resets baseline on gap (`UNAVAILABLE`/`FAILED`), marks first post-gap event `Completeness.PARTIAL` with note `"baseline reset after observation gap"`, all events carry valid provenance IDs.
- `ProcessPromoter`: identity is `(pid, create_time_epoch)`, PID reuse treated as exit + start, non-child exit codes `None` with `exit_code_availability="NOT_OBSERVABLE"`.
- `CpuPromoter`: 2-state machine (`BELOW`/`ABOVE`) with configurable hysteresis and consecutive sample confirmation.
- `MemoryPromoter`: pressure derived solely from available bytes percentage (cache is not pressure).
- `NetworkPromoter` & `DiskPromoter`: counter reset detection without negative rates; disk throughput computed over actual elapsed monotonic seconds.
- `MetricSeriesBuffer`: bounded time-series ring per metric key with FIFO sample eviction and LRU key eviction.
- `EventPromotionPipeline`: routes results by observer name to promoters and publishes to `EventBus`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 41 source files
pytest -q --cov=cortex_v1 → 224 passed, 5 deselected in 17.02s, 87% coverage
pytest -m integration -v  → 5 passed, 224 deselected in 13.03s
```

### P2.4 — Detection Contracts + Engine + Evidence Window `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Detection Contracts** | IMPLEMENTED | `src/cortex_v1/core/detection/contracts.py` | `tests/test_detection_contracts.py` |
| **EventWindow** | IMPLEMENTED | `src/cortex_v1/core/detection/window.py` | `tests/test_detection_window.py` |
| **DetectionEngine** | IMPLEMENTED | `src/cortex_v1/core/detection/engine.py` | `tests/test_detection_engine.py` |
| **Detection Package Exports** | UPDATED | `src/cortex_v1/core/detection/__init__.py` | `tests/test_imports.py` |

#### Key facts
- `Detection` envelope strictly validates 8 `__post_init__` invariants: non-empty evidence (>=1), non-empty limitations (>=1), monotonic window bounds, positive recurrence count, tz-aware UTC timestamps, and non-empty summary (<=200 chars).
- `Confidence` is strictly ordinal (`NONE`, `LOW`, `MEDIUM`, `HIGH`), never a percentage.
- `EventWindow`: bounded sliding window with dual eviction (max count and max age) with eviction telemetry; guaranteed insertion order.
- `DetectionEngine`: evaluates registered detectors in exact sequence, isolates crashes into `detector_failures` counters without halting evaluation, and enforces the invariant that detections are never republished to the EventBus (feedback loop prevention).

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 44 source files
pytest -q --cov=cortex_v1 → 240 passed, 5 deselected in 14.05s, 87% coverage
pytest -m integration -v  → 5 passed, 240 deselected in 9.90s
```

### P2.5 — The Six Detectors `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Rule Base Utilities** | IMPLEMENTED | `src/cortex_v1/core/detection/rules/base.py` | `tests/test_rule_rapid_spawn.py` |
| **RapidProcessSpawnRule** | IMPLEMENTED | `src/cortex_v1/core/detection/rules/rapid_spawn.py` | `tests/test_rule_rapid_spawn.py` |
| **ShortLivedProcessStormRule** | IMPLEMENTED | `src/cortex_v1/core/detection/rules/short_lived.py` | `tests/test_rule_short_lived.py` |
| **MetricSpikeRule** | IMPLEMENTED | `src/cortex_v1/core/detection/rules/spike.py` | `tests/test_rule_spike.py` |
| **ConnectionSurgeRule** | IMPLEMENTED | `src/cortex_v1/core/detection/rules/conn_surge.py` | `tests/test_rule_conn_surge.py` |
| **ThresholdFlappingRule** | IMPLEMENTED | `src/cortex_v1/core/detection/rules/flapping.py` | `tests/test_rule_flapping.py` |
| **PressureCombinationRule** | IMPLEMENTED | `src/cortex_v1/core/detection/rules/pressure_comb.py` | `tests/test_rule_pressure_comb.py` |
| **Rules Package Exports** | UPDATED | `src/cortex_v1/core/detection/rules/__init__.py` | `tests/test_imports.py` |
| **Detection Package Exports** | UPDATED | `src/cortex_v1/core/detection/__init__.py` | `tests/test_imports.py` |

#### Key facts
- All 6 detection rules are transparent, deterministic, evidence-linked, and state explicit limitations.
- `rapid_spawn.v1`: detects >= N process starts for the same image within window; sets scope `image:{image_name}`.
- `short_lived.v1`: detects >= N process exits with short lifetimes (<= max_lifetime) for the same image within window.
- `spike.v1`: detects z-score standard deviation excursions above baseline in `MetricSeriesBuffer`; requires min_samples.
- `conn_surge.v1`: detects >= N socket creations within window; scales confidence (`HIGH` if attributed, `LOW` if unattributed).
- `flapping.v1`: detects >= N state transitions across thresholds within window; identifies oscillating boundary.
- `pressure_comb.v1`: correlates multi-domain concurrent CPU excursion and non-normal Memory pressure.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 52 source files
pytest -q --cov=cortex_v1 → 258 passed, 5 deselected in 14.62s, 88% coverage
pytest -m integration -v  → 5 passed, 258 deselected in 9.45s
```

### P2.6 — Alert-Storm Suppression `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **AlertStormSuppressor** | IMPLEMENTED | `src/cortex_v1/core/detection/suppression.py` | `tests/test_suppression.py` |
| **Detection Package Exports** | UPDATED | `src/cortex_v1/core/detection/__init__.py` | `tests/test_imports.py` |

#### Key facts
- `AlertStormSuppressor`: implements `DetectionSuppressor` protocol.
- First alert for key `(rule_id, scope_key)` is admitted immediately with `recurrence_count=1`.
- Repeated alerts within `cooldown_seconds` are collapsed without alert storms; updates `last_seen_utc = max(...)`, increments `recurrence_count`, and accumulates unique evidence up to `max_evidence_per_scope` (marking `evidence_truncated=True` if exceeded).
- `flush_expired(now_utc)`: emits a summary `Detection` carrying the final recurrence count and cumulative evidence once the cooldown interval expires.
- Scope-isolated and bounded with LRU capacity management (`max_scopes=1000`).

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 53 source files
pytest -q --cov=cortex_v1 → 264 passed, 5 deselected in 14.59s, 88% coverage
pytest -m integration -v  → 5 passed, 264 deselected in 10.06s
```

### P2.7 — Language Discipline Lint `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Language Discipline Lint** | IMPLEMENTED | `tests/test_lint_language_discipline.py` | `tests/test_lint_language_discipline.py` |

#### Key facts
- Automated AST and text scanning test enforcing ADR-015 language discipline across all code in `src/cortex_v1/core/detection/`.
- Verifies zero occurrences of ungrounded, alarmist vocabulary: `malicious`, `malware`, `threat`, `attack`, `attacker`, `compromise`, `compromised`, `bad actor`, `hacker`, `suspicious`.
- Dynamically executes all 6 detection rules on sample events and verifies that all emitted summaries and limitations tuples are completely clean of forbidden vocabulary.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 53 source files
pytest -q --cov=cortex_v1 → 266 passed, 5 deselected in 14.73s, 88% coverage
pytest -m integration -v  → 5 passed, 266 deselected in 9.41s
```

### P2.8 — Wiring, Operator CLI, Golden Replay Scenarios, Docs `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Event & Detection Ring Buffers** | IMPLEMENTED | `src/cortex_v1/core/events/buffers.py` | `tests/test_buffers.py` |
| **Deterministic Replay Engine** | IMPLEMENTED | `src/cortex_v1/core/replay.py` | `tests/test_golden_replay.py` |
| **Golden Scenario Fixtures** | IMPLEMENTED | `tests/golden/*.json` (6 scenarios) | `tests/test_golden_replay.py` |
| **Phase 2 Subsystem Wiring** | IMPLEMENTED | `src/cortex_v1/core/bootstrap.py` | `tests/test_cli_phase2.py` |
| **Phase 2 Operator CLI** | IMPLEMENTED | `src/cortex_v1/cli.py` (`events`, `detect`, `replay`) | `tests/test_cli_phase2.py` |
| **Documentation** | IMPLEMENTED | `docs/USER_GUIDE.md`, `docs/ARCHITECTURE.md` | - |

#### Key facts
- Bounded ring buffers (`EventRingBuffer` capacity 1000, `DetectionRingBuffer` capacity 500) supporting filtered queries by lane, event type, severity, and rule.
- Full end-to-end integration: `ObservationScheduler` promotes through `EventPromotionPipeline`, publishes to two-lane `EventBus`, and evaluates against `DetectionEngine` with crash isolation and `AlertStormSuppressor`.
- 6 golden scenarios (`rapid_spawn`, `short_lived`, `cpu_spike`, `conn_surge`, `flapping`, `pressure_comb`) verified for bit-for-bit replay determinism across repeated executions.
- Complete CLI commands: `cortex events tail/stats`, `cortex detect tail/stats`, and `cortex replay <scenario_path>`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 55 source files
pytest -q --cov=cortex_v1 → 280 passed, 5 deselected in 16.00s, 88% coverage
pytest -m integration -v  → 5 passed, 280 deselected in 11.38s
```

---

## Phase 3 — Memory: Episodes, Timeline & Replay (v0.3.0)

### P3.0 — Phase 2 Exit-Gate Verification, Surface Inventory & Scaffolding `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Storage Package Scaffold** | IMPLEMENTED | `src/cortex_v1/core/storage/__init__.py` | `tests/test_imports.py` |
| **Episodes Package Scaffold** | IMPLEMENTED | `src/cortex_v1/core/episodes/__init__.py` | `tests/test_imports.py` |
| **Timeline Package Scaffold** | IMPLEMENTED | `src/cortex_v1/core/timeline/__init__.py` | `tests/test_imports.py` |
| **Self-Monitoring Package Scaffold** | IMPLEMENTED | `src/cortex_v1/core/selfmon/__init__.py` | `tests/test_imports.py` |
| **Phase 2 Surface Inventory** | IMPLEMENTED | `docs/PHASE2_SURFACE.md` | `tests/test_phase2_surface_doc.py` |
| **Architecture Decision Records** | IMPLEMENTED | `docs/adr/ADR-016` to `ADR-019` | - |

#### Key facts
- Phase 2 exit gate verified 100% green: 280 unit/e2e tests passed, 5 live integration tests passed, 88% statement coverage, 55 clean source files.
- `docs/PHASE2_SURFACE.md` comprehensively catalogs all public symbols across `core.events` and `core.detection` with file and line numbers.
- `tests/test_phase2_surface_doc.py` enforces that `PHASE2_SURFACE.md` remains in sync with `core.events.__all__` and `core.detection.__all__`.
- Four Phase 3 ADRs recorded: ADR-016 (SQLite & Concurrency), ADR-017 (Episodes & Lifecycle), ADR-018 (Retention & Integrity), and ADR-019 (Self-Monitoring & Recursion Guard).
- `storage` pytest marker registered in `pyproject.toml`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 59 source files
pytest -q --cov=cortex_v1 → 281 passed, 5 deselected in 16.20s, 88% coverage
pytest -m integration -v  → 5 passed, 281 deselected in 11.20s
```

### P3.1 — Storage Contracts, Time Format, Schema v1, Migration Runner `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Fixed-Width UTC Time Format** | IMPLEMENTED | `src/cortex_v1/core/storage/timeformat.py` | `tests/test_storage_timeformat.py` |
| **Storage Contracts & State Enums** | IMPLEMENTED | `src/cortex_v1/core/storage/contracts.py` | `tests/test_storage_schema.py` |
| **Storage Error Taxonomy** | IMPLEMENTED | `src/cortex_v1/core/storage/errors.py` | `tests/test_storage_migrator.py` |
| **Schema v1 Initial DDL** | IMPLEMENTED | `src/cortex_v1/core/storage/migrations/0001_initial.sql` | `tests/test_storage_schema.py` |
| **Migration Runner** | IMPLEMENTED | `src/cortex_v1/core/storage/migrator.py` | `tests/test_storage_migrator.py` |
| **Storage Configuration** | IMPLEMENTED | `src/cortex_v1/core/configuration.py` (`StorageConfig`) | `tests/test_storage_schema.py` |

#### Key facts
- Fixed-width 27-character UTC timestamp encoding (`format_utc`, `parse_utc`) ensures microsecond precision and guarantees that lexicographic ordering strictly equals chronological ordering.
- Complete Schema v1 DDL (10 tables, 17 indexes) implemented in `0001_initial.sql` matching §F.2 verbatim.
- Migration runner with SHA-256 checksum verification, contiguous version enforcement, single-transaction atomic migrations with rollback on failure, and schema-too-new rejection.
- Additive `StorageConfig` with production defaults integrated into `AppConfiguration`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 64 source files
pytest -q --cov=cortex_v1 → 302 passed, 5 deselected in 16.90s, 88% coverage
pytest -m integration -v  → 5 passed, 302 deselected in 10.75s
pytest -m storage -v      → 8 passed in 0.74s
```

### P3.2 — Storage Engine: Pragmas, Writer Thread, Read-Only Pool, Degraded Mode & Spill Buffer `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Explicit WAL Checkpoint Manager** | IMPLEMENTED | `src/cortex_v1/core/storage/checkpoint.py` | `tests/test_storage_checkpoint.py` |
| **Thread-Isolated Storage Writer** | IMPLEMENTED | `src/cortex_v1/core/storage/writer.py` | `tests/test_storage_writer.py` |
| **Bounded Read-Only Pool & Thread Guard** | IMPLEMENTED | `src/cortex_v1/core/storage/readers.py` | `tests/test_storage_readers.py` |
| **Central Storage Engine & Degraded Spill** | IMPLEMENTED | `src/cortex_v1/core/storage/engine.py` | `tests/test_storage_engine.py`, `tests/test_storage_degraded.py` |

#### Key facts
- `StorageEngine` manages strict single-writer concurrency with bounded work queue, WAL pragmas, exclusive process locking (`cortex.lock`), and UNC path guards.
- `ReadOnlyConnectionPool` provides thread-safe bounded read-only connection pooling with timeout protection and runtime `StorageThreadViolationError` guard against event loop execution.
- `StorageWriter` batches statements into single transactions with transient lock exponential retry/jitter, individual unit isolation for poison units, and throttled explicit WAL checkpoints.
- Degraded mode state machine (`HEALTHY -> DEGRADED -> RECOVERING -> HEALTHY`) with bounded drop-oldest spill buffer and FIFO replay on recovery.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 68 source files
pytest -q --cov=cortex_v1 → 325 passed, 5 deselected in 21.86s, 88% coverage
pytest -m integration -v  → 5 passed, 325 deselected in 10.92s
pytest -m storage -v      → 27 passed in 1.41s
```

### P3.3 — Write Repositories: Capabilities, Observations, Events, Detections, Evidence Links & Runner Wiring `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Capability Repository** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/capabilities.py` | `tests/test_repo_capabilities.py` |
| **Observation Repository** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/observations.py` | `tests/test_repo_observations.py` |
| **Event Repository & Links** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/events.py` | `tests/test_repo_events.py` |
| **Detection Repository & Evidence** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/detections.py` | `tests/test_repo_detections.py` |
| **Health Metrics Repository** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/health.py` | `tests/test_repo_health.py` |
| **Persistence Subscriber & Sink** | IMPLEMENTED | `src/cortex_v1/core/storage/persistence_subscriber.py` | `tests/test_persistence_subscriber.py` |
| **Runner Detection Sink Hook** | IMPLEMENTED | `src/cortex_v1/core/replay.py` | `tests/test_runner_detection_sink.py` |
| **AST SQL Interpolation Lint** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/` | `tests/test_lint_no_sql_interpolation.py` |

#### Key facts
- All repository methods build pure `WriteUnit`s with parameterized `Statement`s without executing SQL directly.
- Events and their observation links are appended together in a single atomic `WriteUnit` (`INSERT ... ON CONFLICT(event_id) DO NOTHING`).
- Detections and their evidence links are appended together in a single atomic `WriteUnit` (`INSERT ... ON CONFLICT(detection_id) DO NOTHING`).
- Additive `detection_sink` parameter on `ReplayEngine.run` with isolated try/except execution ensuring no sink crash ever affects detection evaluation or suppression.
- `PersistenceSubscriber` receives bus events and engine detections with zero I/O on the bus thread and transparent counter tracking.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 75 source files
pytest -q --cov=cortex_v1 → 347 passed, 5 deselected in 29.67s, 88% coverage
pytest -m integration -v  → 5 passed, 347 deselected in 13.45s
pytest -m storage -v      → 39 passed in 4.36s
```

---

## Phase 2 Milestone: COMPLETE (v0.2.0)
All Phase 2 tasks (P2.0–P2.8) are complete, passing all unit, integration, and lint gates with 88% test coverage across 55 source files.

---

## Phase 1 — Foundation & Observers

### 1. Implemented Components & Real File Paths

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Immutable Snapshots** | IMPLEMENTED | `src/cortex_v1/core/snapshots.py` | `tests/test_snapshots.py` |
| **Result Invariants** | IMPLEMENTED | `src/cortex_v1/core/contracts.py` | `tests/test_observation_result.py` |
| **Capability Probe** | IMPLEMENTED | `src/cortex_v1/core/capability_probe.py` | `tests/test_capability_probe.py` |
| **Clock & Random Primitives** | IMPLEMENTED | `src/cortex_v1/core/clock.py` | `tests/test_scheduler.py` |
| **Scheduler & Health** | IMPLEMENTED | `src/cortex_v1/core/scheduler.py` | `tests/test_scheduler.py`, `tests/test_failure_isolation.py` |
| **Adapter Taxonomy & Protocols** | IMPLEMENTED | `src/cortex_v1/core/adapters/` | `tests/test_adapters.py`, `tests/test_adapters_psutil.py` |
| **Base Observer** | IMPLEMENTED | `src/cortex_v1/core/observers/base.py` | `tests/test_observers_base.py`, `tests/test_lint_observers.py` |
| **CPU Observer** | IMPLEMENTED | `src/cortex_v1/core/observers/cpu.py` | `tests/test_cpu_observer.py` |
| **Memory Observer** | IMPLEMENTED | `src/cortex_v1/core/observers/memory.py` | `tests/test_all_observers.py` |
| **Process Observer** | IMPLEMENTED | `src/cortex_v1/core/observers/process.py` | `tests/test_all_observers.py` |
| **Network Observer** | IMPLEMENTED | `src/cortex_v1/core/observers/network.py` | `tests/test_all_observers.py` |
| **Disk Observer** | IMPLEMENTED | `src/cortex_v1/core/observers/disk.py` | `tests/test_all_observers.py` |
| **Bootstrap & DI Wiring** | IMPLEMENTED | `src/cortex_v1/core/bootstrap.py` | `tests/test_bootstrap.py` |
| **Operator CLI (`doctor`, `status`)** | IMPLEMENTED | `src/cortex_v1/cli.py` | `tests/test_bootstrap.py` |
| **Fabrication Guards** | IMPLEMENTED | `src/cortex_v1/core/snapshots.py` | `tests/test_fabrication_guards.py` |

---

## 2. Test Suite Execution & Coverage Evidence

### Unit Test Suite
Command: `pytest -q --cov=cortex_v1`
```text
........................................................................ [ 51%]
.....................................................................    [100%]
=============================== tests coverage ================================
______________ coverage: platform win32, python 3.13.14-final-0 _______________

Name                                       Stmts   Miss  Cover
--------------------------------------------------------------
src\cortex_v1\__init__.py                     14      0   100%
src\cortex_v1\cli.py                         157     48    69%
src\cortex_v1\core\__init__.py                 0      0   100%
src\cortex_v1\core\abstractions.py            27      7    74%
src\cortex_v1\core\adapters\__init__.py      215     54    75%
src\cortex_v1\core\adapters\errors.py          9      0   100%
src\cortex_v1\core\bootstrap.py              130      8    94%
src\cortex_v1\core\capability_probe.py       128     27    79%
src\cortex_v1\core\clock.py                   86      8    91%
src\cortex_v1\core\configuration.py           80     13    84%
src\cortex_v1\core\contracts.py              148      2    99%
src\cortex_v1\core\di.py                      63      7    89%
src\cortex_v1\core\logging.py                 43      3    93%
src\cortex_v1\core\observers\__init__.py       7      0   100%
src\cortex_v1\core\observers\base.py          75      4    95%
src\cortex_v1\core\observers\cpu.py           12      0   100%
src\cortex_v1\core\observers\disk.py          12      0   100%
src\cortex_v1\core\observers\memory.py        12      0   100%
src\cortex_v1\core\observers\network.py       12      0   100%
src\cortex_v1\core\observers\process.py       13      0   100%
src\cortex_v1\core\plugins.py                138     38    72%
src\cortex_v1\core\sandbox.py                 65      4    94%
src\cortex_v1\core\scheduler.py              163     18    89%
src\cortex_v1\core\snapshots.py              102      0   100%
--------------------------------------------------------------
TOTAL                                       1711    241    86%
141 passed, 5 deselected in 13.54s
```

### Static Analysis
- `ruff check .`:
  ```text
  All checks passed!
  ```
- `mypy src`:
  ```text
  Success: no issues found in 24 source files
  ```

### Integration Suite (Real psutil on Live Host)
Command: `pytest -m integration -v`
```text
tests/test_adapters_psutil.py::test_psutil_cpu_reader_real_interaction PASSED [ 20%]
tests/test_adapters_psutil.py::test_psutil_memory_reader_real_interaction PASSED [ 40%]
tests/test_adapters_psutil.py::test_psutil_process_reader_real_interaction PASSED [ 60%]
tests/test_adapters_psutil.py::test_psutil_network_reader_real_interaction PASSED [ 80%]
tests/test_adapters_psutil.py::test_psutil_disk_reader_real_interaction PASSED [100%]
5 passed, 135 deselected in 13.17s
```

---

## 3. Live-Windows Validation

Status: **verified**

### Output Evidence: `cortex doctor`
```text
Cortex Doctor -- Capability & Environment Diagnostics

Environment: production
Adapter:     PsutilSystemAdapter

Capability Statuses:
  [SUPPORTED]    diagnostics.run
    Mechanism:  in-memory
    Privilege:  standard
  [SUPPORTED]    events.emit
    Mechanism:  in-memory
    Privilege:  standard
  [SUPPORTED]    events.read
    Mechanism:  in-memory
    Privilege:  standard
  [SUPPORTED]    system.cpu.read
    Mechanism:  psutil.cpu_percent
    Privilege:  standard
  [SUPPORTED]    system.disk.read
    Mechanism:  psutil.disk_io_counters
    Privilege:  standard
  [SUPPORTED]    system.info.read
    Mechanism:  platform.uname + clock
    Privilege:  standard
  [SUPPORTED]    system.memory.read
    Mechanism:  psutil.virtual_memory
    Privilege:  standard
  [SUPPORTED]    system.network.read
    Mechanism:  psutil.net_io_counters
    Privilege:  standard
  [SUPPORTED]    system.process.read
    Mechanism:  psutil.process_iter
    Privilege:  standard
  [SUPPORTED]    timeline.read
    Mechanism:  in-memory
    Privilege:  standard

Cortex system diagnostics verified successfully.
```

### Output Evidence: `cortex doctor --json`
```json
{
  "environment": "production",
  "adapter": "PsutilSystemAdapter",
  "capabilities": {
    "diagnostics.run": {
      "status": "SUPPORTED",
      "mechanism": "in-memory",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "events.emit": {
      "status": "SUPPORTED",
      "mechanism": "in-memory",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "events.read": {
      "status": "SUPPORTED",
      "mechanism": "in-memory",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "system.cpu.read": {
      "status": "SUPPORTED",
      "mechanism": "psutil.cpu_percent",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "system.disk.read": {
      "status": "SUPPORTED",
      "mechanism": "psutil.disk_io_counters",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "system.info.read": {
      "status": "SUPPORTED",
      "mechanism": "platform.uname + clock",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "system.memory.read": {
      "status": "SUPPORTED",
      "mechanism": "psutil.virtual_memory",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "system.network.read": {
      "status": "SUPPORTED",
      "mechanism": "psutil.net_io_counters",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "system.process.read": {
      "status": "SUPPORTED",
      "mechanism": "psutil.process_iter",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    },
    "timeline.read": {
      "status": "SUPPORTED",
      "mechanism": "in-memory",
      "requires_elevation": false,
      "has_elevation": false,
      "reason": null,
      "is_supported": true,
      "should_schedule": true
    }
  },
  "status": "healthy"
}
```

### Output Evidence: `cortex status`
```text
Cortex v1.0 System Status

Environment:             production
System Adapter:          PsutilSystemAdapter
Capability Sandboxing:   Active
Registered Observers:    5

Observer States:
  - cpu (v1.0.0) [Mechanism: unknown]:
      Total Attempts:       0
      Last Status:          never_run
      Consecutive Failures: 0
      Current Interval:     5.0s
      Backing Off:          False
      Overrun Skips:        0
  - disk (v1.0.0) [Mechanism: unknown]:
      Total Attempts:       0
      Last Status:          never_run
      Consecutive Failures: 0
      Current Interval:     5.0s
      Backing Off:          False
      Overrun Skips:        0
  - memory (v1.0.0) [Mechanism: unknown]:
      Total Attempts:       0
      Last Status:          never_run
      Consecutive Failures: 0
      Current Interval:     5.0s
      Backing Off:          False
      Overrun Skips:        0
  - network (v1.0.0) [Mechanism: unknown]:
      Total Attempts:       0
      Last Status:          never_run
      Consecutive Failures: 0
      Current Interval:     5.0s
      Backing Off:          False
      Overrun Skips:        0
  - process (v1.0.0) [Mechanism: unknown]:
      Total Attempts:       0
      Last Status:          never_run
      Consecutive Failures: 0
      Current Interval:     5.0s
      Backing Off:          False
      Overrun Skips:        0
```

### Output Evidence: `cortex status --json`
```json
{
  "environment": "production",
  "adapter": "PsutilSystemAdapter",
  "is_running": false,
  "registered_observers_count": 5,
  "observers": {
    "cpu": {
      "name": "cpu",
      "version": "1.0.0",
      "mechanism": "unknown",
      "consecutive_failures": 0,
      "last_status": "never_run",
      "last_error_code": "none",
      "last_observed_utc": "unavailable (never observed)",
      "current_interval_seconds": 5.0,
      "is_backing_off": false,
      "timeout_count": 0,
      "skipped_overrun_count": 0,
      "total_attempts": 0
    },
    "disk": {
      "name": "disk",
      "version": "1.0.0",
      "mechanism": "unknown",
      "consecutive_failures": 0,
      "last_status": "never_run",
      "last_error_code": "none",
      "last_observed_utc": "unavailable (never observed)",
      "current_interval_seconds": 5.0,
      "is_backing_off": false,
      "timeout_count": 0,
      "skipped_overrun_count": 0,
      "total_attempts": 0
    },
    "memory": {
      "name": "memory",
      "version": "1.0.0",
      "mechanism": "unknown",
      "consecutive_failures": 0,
      "last_status": "never_run",
      "last_error_code": "none",
      "last_observed_utc": "unavailable (never observed)",
      "current_interval_seconds": 5.0,
      "is_backing_off": false,
      "timeout_count": 0,
      "skipped_overrun_count": 0,
      "total_attempts": 0
    },
    "network": {
      "name": "network",
      "version": "1.0.0",
      "mechanism": "unknown",
      "consecutive_failures": 0,
      "last_status": "never_run",
      "last_error_code": "none",
      "last_observed_utc": "unavailable (never observed)",
      "current_interval_seconds": 5.0,
      "is_backing_off": false,
      "timeout_count": 0,
      "skipped_overrun_count": 0,
      "total_attempts": 0
    },
    "process": {
      "name": "process",
      "version": "1.0.0",
      "mechanism": "unknown",
      "consecutive_failures": 0,
      "last_status": "never_run",
      "last_error_code": "none",
      "last_observed_utc": "unavailable (never observed)",
      "current_interval_seconds": 5.0,
      "is_backing_off": false,
      "timeout_count": 0,
      "skipped_overrun_count": 0,
      "total_attempts": 0
    }
  }
}
```

---

## Phase 3 — Memory: Episodes, Timeline & Replay

### P3.4 — Retention, Rollup, Compaction & Evidence Integrity Guards `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **RetentionConfig** | IMPLEMENTED | `src/cortex_v1/core/configuration.py` | `tests/test_retention.py` |
| **Migration 0002 Rollups DDL** | IMPLEMENTED | `src/cortex_v1/core/storage/migrations/0002_observation_rollups.sql` | `tests/test_storage_schema.py` |
| **RetentionPruner** | IMPLEMENTED | `src/cortex_v1/core/storage/retention.py` | `tests/test_retention.py` |
| **ObservationRollupManager** | IMPLEMENTED | `src/cortex_v1/core/storage/rollup.py` | `tests/test_rollup.py` |
| **CompactionManager** | IMPLEMENTED | `src/cortex_v1/core/storage/compaction.py` | `tests/test_compaction.py` |
| **Storage Package Exports** | UPDATED | `src/cortex_v1/core/storage/__init__.py` | `tests/test_imports.py` |

#### Key facts
- Enforces Rules R1–R6: Reference guards (never delete referenced observations/events/episodes), cross-class auditability (`ResolutionReason.PRUNED_BY_RETENTION`), exact metrics logging to `health_metrics`, row floors per table, max deletes bounds per pass, and deterministic pass order.
- Observation rollups aggregate sample count, available count, min, max, sum across time buckets before payload nulling, strictly preserving missing metrics (never substituting 0 for unavailable samples).
- Explicit-only bounded compaction via `VACUUM` and `PRAGMA incremental_vacuum` reporting pre/post size and duration.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 78 source files
pytest -q --cov=cortex_v1 → 362 passed, 5 deselected in 37.13s, 89% coverage
pytest -m integration -v  → 5 passed, 362 deselected in 11.75s
pytest -m storage -v      → 50 passed, 317 deselected in 18.08s
```

### P3.5 — Episode Contracts & Correlation Keys `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Episode Contracts** | IMPLEMENTED | `src/cortex_v1/core/episodes/contracts.py` | `tests/test_episode_contracts.py` |
| **Correlation Key Derivation** | IMPLEMENTED | `src/cortex_v1/core/episodes/correlation.py` | `tests/test_episode_correlation.py` |
| **Episodes Package Exports** | UPDATED | `src/cortex_v1/core/episodes/__init__.py` | `tests/test_imports.py` |

#### Key facts
- `Episode` dataclass with `__post_init__` enforcing `len(missing_evidence) >= 1` (sampling observers cannot claim omniscience), exact count vs retained list bounds, deterministic actor sorting by `(kind, identity)`, strict UTC timezone-awareness on all datetimes, and state/lifecycle coherence.
- `derive_correlation_key` maps all 7 `EventType` variants deterministically based strictly on identity (including process create time to protect against Windows PID reuse) with zero timestamp inspection.

### P3.6 — Episode Engine: Open, Extend, Merge, Close, Timeout, Capacity `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **EpisodeConfig** | IMPLEMENTED | `src/cortex_v1/core/configuration.py` | (config invariants via engine tests) |
| **EpisodeEngine** | IMPLEMENTED | `src/cortex_v1/core/episodes/engine.py` | `tests/test_episode_engine.py`, `tests/test_episode_merge.py` |
| **generate_summary** | IMPLEMENTED | `src/cortex_v1/core/episodes/summary.py` | `tests/test_episode_summary.py` |
| **Episodes Package Exports** | UPDATED | `src/cortex_v1/core/episodes/__init__.py` | `tests/test_imports.py` |

#### Key facts
- Open-episode map bounded at `max_open_episodes`; capacity close uses total order `(last_activity_at_utc, episode_id)` for deterministic eviction.
- Quiescence (`QUIESCENCE` after `max_gap_seconds`), max-duration (`MAX_DURATION` split with `continues_from_episode_id`), and actor-terminal grace (`ACTOR_TERMINAL` after `terminal_grace_seconds`) are fully implemented.
- Merge requires shared actor identity (`actor_identities` set overlap); temporal proximity alone never merges. Transitive merge depth capped at `max_merge_depth`.
- Process identity always `pid:{pid}@{create_time:.6f}` — never a bare PID, making PID-reuse collisions impossible.
- Summary is template-only, max 200 chars, forbidden-vocabulary free.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 82 source files
pytest -q --cov=cortex_v1 → 409 passed, 5 deselected in 34.81s (88% coverage)
pytest -m integration -v  → 5 passed, 409 deselected in 12.57s
pytest -m storage -v      → 50 passed, 364 deselected in 15.44s
```

### P3.7 — Episode Persistence, Event and Detection Linkage, Restart Recovery `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **EpisodeRepository** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/episodes.py` | `tests/test_repo_episodes.py` |
| **close_orphaned_open_episodes** | IMPLEMENTED | `src/cortex_v1/core/episodes/recovery.py` | `tests/test_episode_recovery.py` |
| **Storage & Episodes Exports** | UPDATED | `src/cortex_v1/core/storage/repositories/__init__.py`, `src/cortex_v1/core/episodes/__init__.py` | `tests/test_imports.py` |

#### Key facts
- `EpisodeRepository.apply(change, now_utc)` writes `episodes` row, `episode_actors` rows, and updates `events.episode_id` / `detections.episode_id` in a single atomic `WriteUnit` transaction.
- Merged episode rows are updated with `state='merged'`, `merged_into_episode_id`, and `close_reason='merged'`. They are never deleted.
- Startup restart recovery (`close_orphaned_open_episodes`) closes every orphan `OPEN` episode from previous runs with `reason=PROCESS_RESTART`, `completeness=DEGRADED`, and notes lost in-memory correlation state. Idempotent on restart loops.
- `ORDER BY opened_at_utc ASC, episode_id ASC` ensures total and deterministic query ordering.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 84 source files
pytest -q --cov=cortex_v1 → 422 passed, 5 deselected in 38.15s (89% coverage)
pytest -m integration -v  → 5 passed, 422 deselected in 11.79s
pytest -m storage -v      → 61 passed, 366 deselected in 17.41s
```

### P3.8 — Internal Timeline Query API: Keyset Pagination & Coverage Resolution `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Timeline Contracts** | IMPLEMENTED | `src/cortex_v1/core/timeline/contracts.py` | `tests/test_timeline_query.py` |
| **Keyset Cursors** | IMPLEMENTED | `src/cortex_v1/core/timeline/cursors.py` | `tests/test_timeline_query.py` |
| **Similarity Scoring** | IMPLEMENTED | `src/cortex_v1/core/timeline/similarity.py` | `tests/test_timeline_query.py` |
| **TimelineEngine** | IMPLEMENTED | `src/cortex_v1/core/timeline/queries.py` | `tests/test_timeline_query.py` |
| **Timeline Package Exports** | UPDATED | `src/cortex_v1/core/timeline/__init__.py` | `tests/test_imports.py` |

#### Key facts
- Implements all 5 timeline queries: `what_happened`, `what_changed_before`, `activity_for_actor`, `similar_episodes`, and `has_happened_before`.
- Mandatory `RetentionCoverage` on every `TimelinePage`, distinguishing empty results from un-retained windows.
- Keyset pagination with opaque base64 cursors binding `query_fingerprint` to prevent cross-query reuse; zero `OFFSET` and zero internal rowid exposure.
- Total, stable, deterministic sorting (`ORDER BY occurred_at_utc ASC, event_id ASC`).
- Integer-only episode similarity scoring sorted by `(-score, episode_id ASC)`.
- Three-valued recurrence query answering (`yes`, `no_within_retention`, `unknown_insufficient_coverage`).

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 88 source files
pytest -q --cov=cortex_v1 → 437 passed, 5 deselected in 36.78s (88% coverage)
pytest -m integration -v  → 5 passed, 437 deselected in 10.23s
pytest -m storage -v      → 72 passed, 370 deselected in 18.39s
```

### P3.9 — Deterministic Replay Harness Over Stored Evidence `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Replay Contracts** | IMPLEMENTED | `src/cortex_v1/core/timeline/replay_contracts.py` | `tests/test_replay.py` |
| **StoredEvidenceReplayEngine** | IMPLEMENTED | `src/cortex_v1/core/timeline/replay.py` | `tests/test_replay.py`, `tests/test_replay_schema_drift.py` |
| **Timeline Package Exports** | UPDATED | `src/cortex_v1/core/timeline/__init__.py` | `tests/test_imports.py` |

#### Key facts
- Reads SQLite DB strictly in read-only mode (`?mode=ro`, `PRAGMA query_only = ON`); never opens writable connection.
- Completely isolated from live system: never invokes `psutil`, never publishes or touches `EventBus`.
- Bit-for-bit replay determinism verified twice in same process and across re-instantiations.
- Stored `detection_id`s matched, unmatched, and new are accurately categorized.
- Schema version drift detection: raises `SchemaDriftError` unless `allow_schema_drift=True`; lists all drifted records in `drift_notes`.
- Mandatory `RetentionCoverage` reported on result, bounded time range strictly enforced.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 90 source files
pytest -q --cov=cortex_v1 → 448 passed, 5 deselected in 36.17s (88% coverage)
pytest -m integration -v  → 5 passed, 448 deselected in 10.23s
pytest -m storage -v      → 81 passed, 372 deselected in 19.55s
```

### P3.10 — Self-Monitoring & Recursion Guard `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Self-Metrics Adapter** | IMPLEMENTED | `src/cortex_v1/core/adapters/self_metrics.py` | `tests/test_self_metrics_adapter.py` |
| **Selfmon Contracts** | IMPLEMENTED | `src/cortex_v1/core/selfmon/contracts.py` | `tests/test_selfmon_collector.py` |
| **Recursion Guard** | IMPLEMENTED | `src/cortex_v1/core/selfmon/recursion_guard.py` | `tests/test_recursion_guard.py` |
| **Selfmon Collector** | IMPLEMENTED | `src/cortex_v1/core/selfmon/collector.py` | `tests/test_selfmon_collector.py` |
| **Pipeline Integration** | EXTENDED | `src/cortex_v1/core/events/pipeline.py` | `tests/test_pipeline_recursion_guard.py` |
| **Adapters Export** | EXTENDED | `src/cortex_v1/core/adapters/__init__.py` | `tests/test_imports.py` |

#### Key facts
- Cortex measures its own resource consumption (CPU, RSS, threads, handles/open files) against ADR-012 budget.
- Self-metrics are written strictly to `health_metrics` table; NEVER published to `EventBus` and NEVER entered into `EventWindow`.
- Recursion guard matches on full identity (`pid:{pid}@{create_time:.6f}`), preventing recursion while protecting reused PIDs from false suppression.
- Suppressed self-events are explicitly counted (`suppressed_count()`), ensuring zero invisible drops.
- ADR-012 budget breaches are reported as measured facts, not alerts, preventing alert feedback loops.
- `psutil` is strictly isolated to adapter layer, enforced by AST lint.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 94 source files
pytest -q --cov=cortex_v1 → 464 passed, 5 deselected in 37.87s (88% coverage)
pytest -m integration -v  → 5 passed, 464 deselected in 9.80s
pytest -m storage -v      → 82 passed, 387 deselected in 19.79s
```

### P3.11 — Wiring, Operator CLI, Golden Scenarios (T1–T8), Crash Recovery, Docs & Exit Gate `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Bootstrap Wiring** | EXTENDED | `src/cortex_v1/core/bootstrap.py` | `tests/test_bootstrap.py` |
| **Operator CLI Surface** | EXTENDED | `src/cortex_v1/cli.py` | `tests/test_cli_phase3.py`, `tests/test_cli_phase2.py` |
| **Crash Recovery & Restart** | IMPLEMENTED | `src/cortex_v1/core/episodes/recovery.py` | `tests/test_crash_recovery.py` |
| **Golden Scenarios (T1–T8)** | IMPLEMENTED | `tests/golden/phase3/**` | `tests/test_golden_phase3.py` |
| **Documentation** | UPDATED | `docs/USER_GUIDE.md`, `docs/ARCHITECTURE.md` | — |

#### Key facts
- Full operator CLI surface implemented with `--json` support across all commands:
  - `cortex timeline`: Keyset pagination, actor/type filters, honesty banners.
  - `cortex episodes` & `cortex episode <id>`: Query open/closed episodes, detail inspection with actor and evidence provenance.
  - `cortex similar <id>`: Integer similarity scoring (0–100) and ordinal confidence bands (`WEAK`, `MODERATE`, `STRONG`).
  - `cortex recurrence`: Three-valued honesty (`yes`, `no_within_retention`, `unknown_insufficient_coverage`).
  - `cortex replay`: In-memory scenario files and stored SQLite database range replay with schema drift enforcement.
  - `cortex db`: `stats`, `checkpoint`, `integrity-check`, and `prune` (with required `--confirm` for live passes).
  - `cortex self`: Self-resource snapshot and ADR-012 budget fact evaluator.
  - `cortex events` & `cortex detect`: Added `--source db,ring` (defaulting to `db`).
  - `cortex status`: Additive `persistence` section preserving all pre-existing Phase 1 and 2 keys.
- Crash recovery: Orphaned open episodes surviving ungraceful process terminations are identified on restart and force-closed with `close_reason = PROCESS_RESTART`, `completeness = DEGRADED`, and audit trail notes in `missing_evidence`.
- 8 Golden Scenarios verified:
  - T1: restart-integrity
  - T2: episode-merge
  - T3: no-false-merge
  - T4: pid-reuse
  - T5: retention-boundary
  - T6: storage-degraded
  - T7: replay-determinism
  - T8: self-observation
- Live Windows box execution verified (`cortex doctor`, `cortex status`, `cortex db stats`, `cortex self`, `cortex run --duration 6`).

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 94 source files
pytest -q --cov=cortex_v1 → 480 passed, 5 deselected in 50.56s (86% coverage)
pytest -m integration -v  → 5 passed, 480 deselected in 11.89s
pytest -m storage -v      → 82 passed, 403 deselected in 29.30s
```

---

## Phase 4 — Product Surface (v0.4.0)

### P4.0 — Phase 3 Exit-Gate Verification, Surface Inventory & Scaffolding `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Presentation Package** | SCAFFOLDED | `src/cortex_v1/presentation/__init__.py` | `tests/test_phase4_scaffolding.py` |
| **API Package** | SCAFFOLDED | `src/cortex_v1/api/__init__.py` | `tests/test_phase4_scaffolding.py` |
| **Client Package** | SCAFFOLDED | `src/cortex_v1/client/__init__.py` | `tests/test_phase4_scaffolding.py` |
| **TUI Package** | SCAFFOLDED | `src/cortex_v1/tui/__init__.py` | `tests/test_phase4_scaffolding.py` |
| **Surface Inventory** | CREATED | `docs/PHASE3_SURFACE.md` | `tests/test_phase3_surface_doc.py` |
| **ADR-020 Loopback Transport** | WRITTEN | `docs/adr/ADR-020-loopback-api-transport.md` | — |
| **ADR-021 Process Split** | WRITTEN | `docs/adr/ADR-021-process-split-and-client-boundary.md` | — |
| **ADR-022 Templates & NullReasoner** | WRITTEN | `docs/adr/ADR-022-deterministic-explanation-and-templates.md` | — |
| **ADR-023 Epistemic UI & Access** | WRITTEN | `docs/adr/ADR-023-epistemic-ui-contract-and-accessibility.md` | — |
| **ADR-024 Mockup Deviations** | WRITTEN | `docs/adr/ADR-024-mockup-deviations.md` | — |
| **ADR-025 Untrusted String Defense** | WRITTEN | `docs/adr/ADR-025-untrusted-string-rendering.md` | — |
| **Configuration Extensions** | EXTENDED | `src/cortex_v1/core/configuration.py` | `tests/test_phase4_scaffolding.py` |
| **Pyproject Extensions** | EXTENDED | `pyproject.toml` | `tests/test_phase4_scaffolding.py` |

#### Phase 4 Baseline Numbers
- **Tests**: 489 passed, 5 deselected (integration)
- **Coverage**: 86% (6377 stmts, 886 miss)
- **Source files**: 98 (up from 94)
- **Pytest markers registered**: `integration`, `storage`, `api`, `tui`, `snapshot`, `bench`
- **Optional dependencies declared**: `tui = ["textual>=0.60,<1.0"]`

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 98 source files
pytest -q --cov=cortex_v1 → 489 passed, 5 deselected in 47.98s (86% coverage)
pytest -m integration -v  → 5 passed, 489 deselected in 12.08s
pytest -m storage -v      → 82 passed, 412 deselected in 20.10s
```

### P4.1 — Presentation Contracts & The Template Catalogue `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Presentation Contracts** | IMPLEMENTED | `src/cortex_v1/presentation/contracts.py` | `tests/test_presentation_contracts.py` |
| **Sanitize Display** | IMPLEMENTED | `src/cortex_v1/presentation/sanitize.py` | `tests/test_sanitize.py` |
| **Quantity Formatter** | IMPLEMENTED | `src/cortex_v1/presentation/formatting.py` | `tests/test_templates.py` |
| **Template Catalogue** | IMPLEMENTED | `src/cortex_v1/presentation/templates.py` | `tests/test_templates.py`, `tests/test_language_discipline_phase4.py` |
| **Presentation Package Exports** | UPDATED | `src/cortex_v1/presentation/__init__.py` | `tests/test_imports.py` |

#### Key facts
- Epistemic taxonomy: `EpistemicLevel` total order with unreachable `CONCLUDED` ceiling.
- Missing reasons: 7 strict `MissingReason` enum members; zero fabricated `0`/`""`/`--`.
- Display sanitization: `sanitize_display()` NFC-normalizes, strips C0/C1 and ANSI escapes, escapes Rich brackets (`\[`), strips bidi/private-use/zero-width chars, collapses whitespace, and truncates by East-Asian display cell width.
- Quantity formatting: `format_quantity()` handles all 9 §F.2.4 unit formats with exact scale and rounding.
- Template catalogue: `TemplateId` enum and frozen `TEMPLATES` mapping with strict slot validation and length bounds.
- Language discipline: AST/text test verifies zero forbidden causal or diagnostic terms in template catalogue and presentation sources.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 102 source files
pytest -q --cov=cortex_v1 → 508 passed, 5 deselected in 43.28s (86% coverage)
pytest -m integration -v  → 5 passed, 508 deselected in 10.87s
pytest -m storage -v      → 82 passed, 431 deselected in 22.90s
```

### P4.2 — The Deterministic Explanation Engine (`NullReasoner`) — Core `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Scope Validation & Clamping** | IMPLEMENTED | `src/cortex_v1/presentation/explanation/scope.py` | `tests/test_explanation_scope.py` |
| **Fact Extraction & Total Ordering** | IMPLEMENTED | `src/cortex_v1/presentation/explanation/facts.py` | `tests/test_explanation_facts.py` |
| **Integer Correlation Scoring** | IMPLEMENTED | `src/cortex_v1/presentation/explanation/correlation.py` | `tests/test_explanation_correlation.py` |
| **Three-Valued Recurrence** | IMPLEMENTED | `src/cortex_v1/presentation/explanation/recurrence.py` | `tests/test_explanation_recurrence.py` |
| **Missing Evidence Derivation** | IMPLEMENTED | `src/cortex_v1/presentation/explanation/missing.py` | `tests/test_explanation_engine.py` |
| **NullReasoner Engine Assembly** | IMPLEMENTED | `src/cortex_v1/presentation/explanation/engine.py` | `tests/test_explanation_engine.py` |

#### Key facts
- Scope: `RangeScope` and `EpisodeScope` validated against `max_range_seconds`, clamped to `[earliest_retained, latest_retained]` with `CoverageBanner.clamped` and `partial` tracking.
- Facts: Emits `Claim` at level `OBSERVED` in fixed category order, sorted by `(occurred_at_utc ASC, event_id ASC)`.
- Correlation: Integer scoring only ($0..12$) based on identity overlap (actor/resource mandatory gate), temporal proximity ($\le 2\text{s} \to 3$, $\le 10\text{s} \to 2$, $\le 60\text{s} \to 1$), direction clarity, recurrence, and data quality. Time proximity alone never correlates.
- Recurrence: Strict three-valued evaluation (`R_SEEN_BEFORE`, `R_NOT_SEEN_IN_WINDOW`, `R_UNKNOWN_NOT_RETAINED`).
- Missing evidence: Derived from capabilities, attribution, pruned references, coverage, truncation, and sampling resolution; never empty (`M_NONE_IDENTIFIED_BY_DESIGN` fallback).
- Determinism: `NullReasonerEngine` is a pure function of inputs + injected `now_utc`, performing zero writes, zero live adapter calls, and zero bus publications.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 109 source files
pytest -q --cov=cortex_v1 → 526 passed, 5 deselected in 45.95s (86% coverage)
pytest -m integration -v  → 5 passed, 526 deselected in 11.30s
pytest -m storage -v      → 82 passed, 449 deselected in 19.55s
```

### P4.3 — Epistemic Policy Engine, Rubric & Degradation `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Confidence Band Enum** | IMPLEMENTED | `src/cortex_v1/presentation/epistemics.py` | `tests/test_epistemics.py` |
| **Confidence Rubric Scoring (0..15)** | IMPLEMENTED | `src/cortex_v1/presentation/epistemics.py` | `tests/test_epistemics.py` |
| **Hard Caps & Policy Engine** | IMPLEMENTED | `src/cortex_v1/presentation/epistemics.py` | `tests/test_epistemics.py` |
| **NullReasoner Policy Integration** | INTEGRATED | `src/cortex_v1/presentation/explanation/engine.py` | `tests/test_explanation_engine.py` |

#### Key facts
- Rubric scoring: 5 sub-scores ($0..3$ each) summing to $0..15$, mapped to ordinal bands (`none`: 0–3, `low`: 4–7, `medium`: 8–11, `high`: 12–15).
- Hard caps:
  - `CAP_NO_ATTRIBUTION`: Missing attribution caps level to $\le \text{CORRELATED}$ and band to $\le \text{LOW}$.
  - `CAP_CAPABILITY`: Unavailable capability caps band to $\le \text{LOW}$.
  - `CAP_COVERAGE`: Partial or clamped coverage caps band to $\le \text{MEDIUM}$.
  - `CAP_SINGLE_SOURCE`: Single evidence source kind caps level to $\le \text{OBSERVED}$.
  - `CAP_NO_ALTERNATIVE`: Unstated alternatives caps `HYPOTHESIZED` to $\text{CORRELATED}$.
  - `CAP_TRUNCATED`: $> 10\%$ event truncation caps band to $\le \text{LOW}$.
  - `CAP_RECURRENCE_UNKNOWN`: Unknown recurrence caps band to $\le \text{MEDIUM}$.
  - `CAP_CONCLUSION_FORBIDDEN`: Rejects `CONCLUDED` outcome with `ValueError`.
- Downgrade-only invariant: Property test verifies `apply_policy()` can only lower or keep level and confidence, never raise.
- Honest degradation: When confidence band is `none` or score $\le 3$, outcome becomes `INSUFFICIENT` and all actor labels are stripped.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 110 source files
pytest -q --cov=cortex_v1 → 536 passed, 5 deselected in 45.28s (86% coverage)
pytest -m integration -v  → 5 passed, 536 deselected in 11.19s
pytest -m storage -v      → 82 passed, 459 deselected in 23.05s
```

### P4.4 — Explanation Golden Fixtures & Scenario U1 (The Constitution Test) `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Deterministic Golden DB Builder** | IMPLEMENTED | `tests/fixtures/db_builder.py` | `tests/test_golden_explanations.py` |
| **Scenario U1 Fixture (Unattributed CPU)** | FROZEN | `tests/golden/phase4/u1_insufficient_attribution/` | `tests/test_golden_explanations.py` |
| **Scenario U1 Constitution Test** | VERIFIED | `src/cortex_v1/presentation/explanation/engine.py` | `tests/test_golden_explanations.py` |
| **Scenario U2 Rich Episode Chips** | VERIFIED | `src/cortex_v1/presentation/explanation/engine.py` | `tests/test_golden_explanations.py` |
| **Scenario U3 Recurrence Retained Window** | VERIFIED | `src/cortex_v1/presentation/explanation/engine.py` | `tests/test_golden_explanations.py` |
| **Scenario U4 Pruned Reference Chip** | VERIFIED | `src/cortex_v1/presentation/contracts.py` | `tests/test_golden_explanations.py` |
| **Scenario U7 Empty vs Clamped Coverage** | VERIFIED | `src/cortex_v1/presentation/explanation/scope.py` | `tests/test_golden_explanations.py` |
| **Byte-Identical Golden Explanation Reproducibility** | FROZEN | `src/cortex_v1/presentation/explanation/engine.py` | `tests/test_golden_explanations.py` |

#### Key facts
- Scenario U1 (Constitution Test): CPU spike without process attribution deterministically yields `INSUFFICIENT` outcome level, `none` confidence band, reports `process_attribution` missing evidence, names no actor anywhere in output, and contains zero forbidden causal vocabulary.
- Scenario U2: Multi-kind evidence references generate discrete chips across observations/events/detections, providing drill-down links.
- Scenario U3: Recurrence window slot reflects exact earliest retained ISO timestamp.
- Scenario U4: Pruned references display as unresolved evidence chips with reason `pruned_by_retention` without being dropped.
- Scenario U7: Empty covered search window (`clamped=False`) is strictly distinguished from clamped out-of-retention query (`clamped=True`, `partial=True`).
- Determinism: Two independent executions against the same input produce identical canonical explanation payloads.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 110 source files
pytest -q --cov=cortex_v1 → 542 passed, 5 deselected in 43.95s (86% coverage)
pytest -m integration -v  → 5 passed, 542 deselected in 10.53s
pytest -m storage -v      → 82 passed, 465 deselected in 19.68s
```













