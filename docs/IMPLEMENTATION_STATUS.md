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

### P4.5 — CLI Read Commands (`capabilities`, `observers`, `timeline`, `episode`, `self`) `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **CLI Render Helpers & Retained Banner** | IMPLEMENTED | `src/cortex_v1/presentation/cli_render.py` | `tests/test_cli_read_commands.py` |
| **P4.5 CLI Read Commands Package** | IMPLEMENTED | `src/cortex_v1/cli_commands/read_commands.py` | `tests/test_cli_read_commands.py` |
| **CLI Read Registration (Extension Point 2)** | REGISTERED | `src/cortex_v1/cli.py` | `tests/test_cli_read_commands.py` |
| **Timeline Query & Duration Parser** | IMPLEMENTED | `src/cortex_v1/cli_commands/read_commands.py` | `tests/test_cli_read_commands.py` |
| **Episode Detail Query & Formatting** | IMPLEMENTED | `src/cortex_v1/cli_commands/read_commands.py` | `tests/test_cli_read_commands.py` |
| **Bounds & Exit Code Enforcement** | ENFORCED | `src/cortex_v1/cli_commands/read_commands.py` | `tests/test_cli_read_commands.py` |

#### Key facts
- Commands: `cortex capabilities`, `cortex observers`, `cortex timeline`, `cortex episode <id>`, `cortex self` fully implemented and registered via Extension Point 2.
- Human mode: Always displays the §F.7.3 retained-window banner (`cortex 0.4.0 | store: OK | retained: <earliest> .. <latest> | reasoning: OFFLINE (deterministic)`) first.
- JSON mode: Emits byte-identical `canonical_json()` outputs with structured envelope, retention coverage metadata, and sanitization.
- Bounds enforcement in CLI layer: `--limit` $\le 500$, range $\le 86400\text{s}$ (`max_range_seconds`), exit code `2` on bounds violation.
- Exit codes (§F.7.2): `0` success, `2` usage/bounds error, `3` store/daemon unavailable, `5` degraded.
- Untrusted string safety: All actor identities, display names, and process summaries are passed through `sanitize_display()` preventing ANSI escape injection.
- Zero mutation to pre-existing `doctor` and `status` command schemas (verified by regression tests).

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 113 source files
pytest -q     → 573 passed, 5 deselected in 36.26s
```

### P4.6 — Deterministic & Redacted Export Bundle (`cortex explain` & `cortex export`) `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Redaction Pipeline & Salted Hashing** | IMPLEMENTED | `src/cortex_v1/presentation/export/redaction.py` | `tests/test_export_bundle.py` |
| **CSV Formula Injection Sanitizer** | IMPLEMENTED | `src/cortex_v1/presentation/export/redaction.py` | `tests/test_export_bundle.py` |
| **Deterministic Export Bundle Builder** | IMPLEMENTED | `src/cortex_v1/presentation/export/bundle.py` | `tests/test_export_bundle.py` |
| **CLI `cortex explain` Command** | IMPLEMENTED | `src/cortex_v1/cli_commands/explain_command.py` | `tests/test_cli_explain.py` |
| **CLI `cortex export` Command** | IMPLEMENTED | `src/cortex_v1/cli_commands/export_command.py` | `tests/test_export_bundle.py` |
| **Additive Registration (Extension Point 2)** | REGISTERED | `src/cortex_v1/cli.py` | `tests/test_cli_explain.py`, `tests/test_export_bundle.py` |

#### Key facts
- `cortex explain`: Fixed-grammar enforcement (`--last`, `--from`/`--to`, `--episode`). Rejects free-text/NLP queries with exit code `2`.
- Assessment rendering: Human mode renders §F.14.2 `CURRENT ASSESSMENT` block (epistemic badge glyph, ordinal confidence, evidence chips, missing evidence list, inspect hint).
- Export layout (§F.8): Creates `<out>/` bundle with `manifest.json` (SHA-256 of each part, scope, retained window, counts, redaction profile) and parts in `ndjson`, `json`, or `csv`.
- Redaction defaults (§F.8.4): Command lines hashed with salted SHA-256 (`[:16]`) + arg count, paths reduced to basenames, usernames hashed (`user_<hash8>`). `--include-command-lines` records opt-in in manifest.
- CSV safety: Neutralizes formula injection (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`).
- Determinism: Byte-identical outputs across runs for identical inputs with stable file order and `LF` newlines.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 118 source files
pytest -q     → 589 passed, 5 deselected in 35.44s
```

### P4.7 — Loopback Read-Only HTTP API Server `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Problem Details Envelope (RFC 7807)** | IMPLEMENTED | `src/cortex_v1/api/errors.py` | `tests/test_api_server.py`, `tests/test_api_auth.py` |
| **Token Manager & Auth Pipeline** | IMPLEMENTED | `src/cortex_v1/api/auth.py` | `tests/test_api_auth.py` |
| **API 2xx Response Envelope** | IMPLEMENTED | `src/cortex_v1/api/envelope.py` | `tests/test_api_server.py`, `tests/test_api_auth.py` |
| **API Limits & Bounds** | IMPLEMENTED | `src/cortex_v1/api/limits.py` | `tests/test_api_limits.py` |
| **ApiServer & Handler** | IMPLEMENTED | `src/cortex_v1/api/server.py` | `tests/test_api_server.py`, `tests/test_api_auth.py`, `tests/test_api_limits.py` |
| **Bootstrap Extension Point 1 Wiring** | WIRED | `src/cortex_v1/core/bootstrap.py` | `tests/test_api_server.py` |

#### Key facts
- Transport (§F.9.1): `http.server.ThreadingHTTPServer` with `daemon_threads = True`, worker concurrency semaphore bounded to `max_workers` (default 4, hard max 16).
- Binding policy (§F.9.3): Defaults strictly to `127.0.0.1` (loopback). Non-loopback binding requires 3-factor opt-in (`allow_non_loopback = true`, restrictive token file permissions, `--i-understand-the-risk`). Missing any $\to$ refuse to bind, count `api_bind_refused`, daemon runs headless without crashing.
- Token auth (§F.9.4): 32-byte URL-safe token in `var/api_token` with `0600` / owner-only permissions. Constant-time verification with `hmac.compare_digest`. `GET /v1/health` is the only unauthenticated route and returns only `{status, api_version, uptime_seconds}` without evidence or paths.
- Store access (§F.9.5): Handler borrows read connection from storage engine reader pool with bounded wait (`read_wait_ms`, default 250ms); pool exhaustion returns 503 `read_pool_exhausted` with `Retry-After: 1`. Zero writer thread or event loop access.
- Limits (§F.9.6): Headers capped at 8 KiB (431 `headers_too_large`), body capped at 64 KiB (413 `body_too_large`), query limits capped at 500 (400 `limit_exceeded`), responses capped at 8 MiB (500 `response_too_large`).
- Lifecycle: Started from `create_app()` / `app.start()`; cleanly stopped on `app.stop()` before storage engine closes.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 123 source files
pytest -q     → 605 passed, 5 deselected in 38.04s
```

### P4.8 — API Read Endpoints, Contracts & Stdlib Client `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **13 API Read Endpoints & Router** | IMPLEMENTED | `src/cortex_v1/api/routes.py` | `tests/test_api_endpoints.py`, `tests/test_api_golden_responses.py` |
| **API Contract & Reference** | DOCUMENTED | `docs/API.md` | `tests/test_api_golden_responses.py` |
| **Golden Response Fixtures (13)** | FROZEN | `tests/golden/phase4/api/*.json` | `tests/test_api_golden_responses.py` |
| **Stdlib HTTP Transport** | IMPLEMENTED | `src/cortex_v1/client/http_transport.py` | `tests/test_client.py` |
| **In-Memory Fake Transport** | IMPLEMENTED | `src/cortex_v1/client/fake_transport.py` | `tests/test_client.py` |
| **Typed CortexClient & Errors** | IMPLEMENTED | `src/cortex_v1/client/api_client.py`, `src/cortex_v1/client/errors.py` | `tests/test_client.py` |

#### Key facts
- All 13 routes (§F.10.2) return byte-frozen §F.10.1 envelopes (`api_version`, `generated_at_utc`, `coverage`, `data`, `next_cursor`, `warnings`).
- `docs/API.md` contains hand-written documentation of all 13 routes, parameter bounds, schemas, and error codes; pinned against route table in test suite.
- Evidence resolution (`GET /v1/evidence/{id}`) distinguishes `resolved`, `pruned_by_retention`, and `reference_not_found`.
- `POST /v1/explain` strictly validates §F.10.3 scope schemas (`range` or `episode`); rejects free text / NLP queries with 400 `unsupported_scope`.
- `HttpTransport`: Uses `urllib.request` with loopback protection, explicit timeouts, bounded reads (8 MiB), no redirects, and Bearer token injection.
- `FakeTransport`: In-memory transport for socketless testing of the TUI using golden JSON fixtures or live routers.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 129 source files
pytest -q     → 622 passed, 5 deselected in 40.31s
```

### P4.9 — TUI Architecture, Layout, CSS & Navigation `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Textual CortexApp & Lifecycles** | IMPLEMENTED | `src/cortex_v1/tui/app.py`, `src/cortex_v1/tui/__init__.py` | `tests/test_tui_shell.py`, `tests/test_tui_snapshot.py` |
| **TCSS Stylesheet & Grid Layout** | IMPLEMENTED | `src/cortex_v1/tui/cortex.tcss` | `tests/test_tui_snapshot.py` |
| **Pure View Models & Builders** | IMPLEMENTED | `src/cortex_v1/tui/viewmodels.py` | `tests/test_panel_state_machine.py`, `tests/test_tui_shell.py` |
| **7-State BasePanel Machine** | IMPLEMENTED | `src/cortex_v1/tui/widgets/base_panel.py` | `tests/test_panel_state_machine.py` |
| **HeaderBar & NavSidebar Widgets** | IMPLEMENTED | `src/cortex_v1/tui/widgets/header_bar.py`, `src/cortex_v1/tui/widgets/nav_sidebar.py` | `tests/test_tui_shell.py`, `tests/test_tui_snapshot.py` |
| **Keymap Registry & Help** | IMPLEMENTED | `src/cortex_v1/tui/keys.py` | `tests/test_tui_shell.py` |
| **`cortex tui` CLI Launcher** | IMPLEMENTED | `src/cortex_v1/cli_commands/tui_command.py`, `src/cortex_v1/cli.py` | `tests/test_tui_shell.py` |
| **TUI Architectural Boundary Lints** | ENFORCED | `tests/test_tui_boundary.py` | `tests/test_tui_boundary.py` |

#### Key facts
- **Process & Architectural Boundary (ADR-021, §F.11)**: `tui/**` operates strictly as an out-of-process client over `CortexClient`. Verified by AST import lints to contain zero imports of `sqlite3`, `psutil`, `core.storage`, `core.observers`, or `core.adapters`.
- **View Model Invariant (§F.11.3)**: Widgets read exclusively from frozen view models; zero widget calls to system clocks or blocking I/O symbols.
- **Refresh Discipline (§F.11.4)**: `set_interval` schedules non-blocking workers with `@work(exclusive=True, thread=True)`; failures increment counters and transition to `STALE` with age display, then `ERROR` after 3 consecutive failures.
- **7-State Machine (§F.13)**: `BasePanel` implements all 7 states (`LOADING`, `READY`, `PARTIAL`, `EMPTY`, `UNAVAILABLE`, `STALE`, `ERROR`), with clear visual distinction between `EMPTY` (no matching records) and `UNAVAILABLE` (missing reason/elevation needed).
- **Header & Reasoning Honesty (§F.14)**: HeaderBar permanently renders `REASONING: OFFLINE (deterministic)` reflecting the absence of an AI model in Phase 4.
- **Terminal Dimension Guard (§F.12.1)**: Below 100×30 minimum, `TERMINAL_TOO_SMALL` overlay renders instead of breaking layout.
- **`cortex tui` Launcher**: Returns exit code 7 (`E_TUI_EXTRA_MISSING`) if Textual is absent, exit code 3 (`E_DAEMON_UNREACHABLE`) if daemon is down, with zero tracebacks.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 136 source files
pytest -q     → 645 passed, 5 deselected in 39.79s
```

### P4.10 — TUI Data Panels (Summary, Processes, Event Stream, Errors, System Info) `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Deterministic Sparkline Renderer** | IMPLEMENTED | `src/cortex_v1/tui/sparkline.py` | `tests/test_sparkline.py` |
| **System Summary Panel** | IMPLEMENTED | `src/cortex_v1/tui/widgets/system_summary.py` | `tests/test_tui_data_panels.py` |
| **Top Processes Panel** | IMPLEMENTED | `src/cortex_v1/tui/widgets/top_processes.py` | `tests/test_tui_data_panels.py` |
| **Live Event Stream Panel** | IMPLEMENTED | `src/cortex_v1/tui/widgets/event_stream.py` | `tests/test_tui_data_panels.py` |
| **Recent Errors Panel** | IMPLEMENTED | `src/cortex_v1/tui/widgets/recent_errors.py` | `tests/test_tui_data_panels.py` |
| **System Information Panel** | IMPLEMENTED | `src/cortex_v1/tui/widgets/system_information.py` | `tests/test_tui_data_panels.py` |
| **View Models & Evidence Refs** | ENHANCED | `src/cortex_v1/tui/viewmodels.py` | `tests/test_tui_data_panels.py` |

#### Key facts
- **Honest Metric Absences**: Missing or unprobed metrics render their explicit `MissingReason` (e.g. `NOT_MEASURED`, `REQUIRES_ELEVATION`), never `0` or `0.0%`.
- **Deterministic Unicode Sparkline**: Integer-bucketed rendering (`\u2581` through `\u2588`) over bounded series; gaps (`None`) render as spaces without linear interpolation.
- **Process Identity (§F.12.3)**: Processes are tracked by `(PID, start_time)` tuple to avoid collisions on OS PID recycling.
- **Live Event Stream & Loss Counters**: Bounded table rendering with visible dropped / coalesced event counters so pipeline gaps are never hidden.
- **Display Sanitization**: Untrusted process names and event payloads are sanitized against ANSI injections, markup exploits, CJK formatting corruption, and unbounded length strings.
- **Traceability**: Every row across all data panels provides an evidence reference (`ev-proc-<pid>`, `evt-<event_id>`) for drilldown.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 142 source files
pytest -q     → 656 passed, 5 deselected in 39.04s
```

### P4.11 — TUI Epistemic Surface: Insights, CURRENT ASSESSMENT, Evidence Drill-Down, Command Palette `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Fixed Grammar Command Parser** | IMPLEMENTED | `src/cortex_v1/tui/palette_grammar.py` | `tests/test_palette_grammar.py` |
| **Command Palette Prompt Widget** | IMPLEMENTED | `src/cortex_v1/tui/widgets/command_prompt.py` | `tests/test_palette_grammar.py` |
| **Evidence Drill-Down Modal** | IMPLEMENTED | `src/cortex_v1/tui/widgets/evidence_modal.py` | `tests/test_evidence_modal.py` |
| **Current Assessment Panel** | IMPLEMENTED | `src/cortex_v1/tui/widgets/assessment.py` | `tests/test_tui_assessment.py` |
| **Cortex Insights Panel** | IMPLEMENTED | `src/cortex_v1/tui/widgets/insights.py` | `tests/test_tui_assessment.py` |

#### Key facts
- **Epistemic Discipline (§F.14, ADR-024)**: Panel permanently renamed to `CURRENT ASSESSMENT`. Renders full epistemic badge block (`glyph + label`, `Confidence: <Band>`, `evidence count`, `missing count`).
- **Insufficient Evidence Honesty**: When outcome is `INSUFFICIENT_EVIDENCE`, panel states `INSUFFICIENT EVIDENCE`, attributes **no** actor, and renders zero cause hypotheses.
- **No Confidence Percentages**: Enforces strict ordinal confidence bands (`High`, `Medium`, `Low`, `Inconclusive`); zero percentages permitted.
- **Unreachable CONCLUDED State**: `CONCLUDED` is strictly unreachable in Phase 4; attempts to supply it are safely mapped to `HYPOTHESIS`.
- **1-Keystroke Evidence Drill-Down (§F.14.4)**: Pressing `Enter` on any claim opens `EvidenceModal` listing all backing references with kind, ID, timestamp, and explicit resolution reasons (`pruned_by_retention`, `reference_not_found`).
- **Fixed-Grammar Palette (§F.15.2)**: `Cortex>` prompt parses fixed EBNF grammar (`explain`, `timeline`, `episode`, `actor`, `filter`, `refresh`, `help`, `quit`). Rejects natural language queries and prompt injections with structured `E_UNKNOWN_COMMAND` and valid command help.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 147 source files
pytest -q     → 695 passed, 5 deselected in 59.66s
```

### P4.12 — Budget Benchmark, Degradation Matrix, End-to-End Scenarios, Docs & Exit Gate `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Resource Budget Benchmark** | VERIFIED | `docs/BENCHMARKS.md` | `tests/test_budget_benchmark.py` |
| **Degradation Matrix (8 states)** | VERIFIED | `docs/DEGRADATION.md` | `tests/test_degradation_matrix.py` |
| **End-to-End Golden Scenarios (U1-U10)** | VERIFIED | `docs/USER_GUIDE.md` | `tests/test_end_to_end_phase4.py` |
| **User & Architecture Documentation** | COMPLETED | `docs/USER_GUIDE.md`, `README.md` | N/A |

#### Key facts
- **Measured Hardware Footprint (§F.17.3, ADR-012)**:
  - Daemon Idle RSS: **52.66 MiB** (Windows x64 baseline; ~17 MiB net daemon delta).
  - TUI Mounted RSS: **56.70 MiB** (well below <120 MiB ceiling).
  - API Read Latency: **avg = 0.171 ms**, **p95 = 0.218 ms** (sub-millisecond throughput).
  - Polling CPU overhead: **< 1.0%** (minimal background impact).
- **Honest Degradation Matrix (§F.13.4)**: All 8 failure/partial states across CLI, API, and TUI tested and verified.
- **Scenario U10 Sweep Verified**: Zero occurrences of `CONCLUDED` and zero confidence percentage numbers across all golden files, snapshots, and templates.
- **Phase 4 Exit Gate Formally Sealed**: All §L requirements satisfied with automated test proofs.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 147 source files
pytest -q     → 709 passed, 8 deselected in 44.13s
```

---

## Phase 5: Reasoning, Recommendations & Controlled Actions (`v1.0.0`)

### P5.0 — Phase 4 Exit-Gate Verification, Surface Inventory & Scaffolding `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Phase 4 Surface Inventory** | CREATED | `docs/PHASE4_SURFACE.md` | `tests/test_phase5_scaffolding.py` |
| **Reasoning Package Skeleton** | SCAFFOLDED | `src/cortex_v1/reasoning/` | `tests/test_phase5_scaffolding.py` |
| **Recommendations Package Skeleton** | SCAFFOLDED | `src/cortex_v1/recommendations/` | `tests/test_phase5_scaffolding.py` |
| **Actions Package Skeleton** | SCAFFOLDED | `src/cortex_v1/actions/` | `tests/test_phase5_scaffolding.py` |
| **Configuration Sections (4)** | IMPLEMENTED | `src/cortex_v1/core/configuration.py` | `tests/test_phase5_scaffolding.py` |
| **Pytest Markers (4)** | CONFIGURED | `pyproject.toml` | `tests/test_phase5_scaffolding.py` |
| **Architecture Decision Records (8)** | CREATED | `docs/adr/ADR-026*.md` .. `ADR-033*.md` | N/A |

#### Key facts
- **Phase 4 Exit Gate Formally Verified**: 709 tests passed, baseline green across ruff, mypy, and pytest before touching Phase 5 code.
- **Surface Inventory (`docs/PHASE4_SURFACE.md`)**: Complete verbatim contract of all Phase 4 symbols consumed by Phase 5.
- **Zero New Dependencies (ADR-026)**: stdlib `urllib.request` over loopback; zero third-party packages added.
- **Discovered Migration Numbering**: Highest existing migration is `0002_observation_rollups.sql` ($N=2$). Phase 5 migrations allocated: `0003_reasoning.sql` (P5.8), `0004_recommendations.sql` (P5.12), `0005_actions.sql` (P5.14).
- **Default-Safe Configs (§F.13)**: `reasoning.provider == "null"`, `actions.enabled == False` by default.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 169 source files
pytest -q     → 735 passed, 8 deselected in 45.16s
```

### P5.1 — Evidence Package Contracts and Deterministic Bounded Builder `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Evidence Domain Contracts & Invariants** | IMPLEMENTED | `src/cortex_v1/reasoning/contracts.py` | `tests/test_evidence_package.py` |
| **Deterministic Bounded Builder** | IMPLEMENTED | `src/cortex_v1/reasoning/evidence.py` | `tests/test_evidence_package.py` |
| **Untrusted Data Quoting** | IMPLEMENTED | `src/cortex_v1/presentation/sanitize.py` | `tests/test_evidence_package.py` |

#### Key facts
- **Canonical Ordering & Ordinal IDs (§F.2)**: Items strictly sorted by `(_KIND_ORDER, occurred_at_utc, template_id, canonical_json(slots), source_refs[0])` and assigned sequential `ev-0001` .. `ev-NNNN` IDs.
- **Budget Enforcement**: Hard-capped by `config.max_package_chars` (raises `EvidenceBudgetExceeded` if exceeded).
- **Item Truncation Accounting**: Exact count of items exceeding `config.max_items` recorded in `truncated_item_count` and `ITEM_BUDGET_TRUNCATED` gap.
- **Strict Invariants**: `len(gaps) >= 1` guaranteed; index maps every ordinal ID 1-to-1 to real store IDs without orphans.
- **Full Quoting Defense**: All untrusted operator strings in item slots and gap slots wrapped via `quoted_data`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 169 source files
pytest -q     → 742 passed, 8 deselected in 44.86s
```

### P5.2 — Evidence Package Golden Fixtures and Bounding Accounting `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Rich Golden Bundle** | IMPLEMENTED | `tests/factories/evidence_factories.py` | `tests/test_evidence_goldens.py` |
| **Sparse Golden Bundle** | IMPLEMENTED | `tests/factories/evidence_factories.py` | `tests/test_evidence_goldens.py` |
| **Capability-Gapped Bundle** | IMPLEMENTED | `tests/factories/evidence_factories.py` | `tests/test_evidence_goldens.py` |
| **Retention-Gapped Bundle** | IMPLEMENTED | `tests/factories/evidence_factories.py` | `tests/test_evidence_goldens.py` |
| **Adversarial Bundle (§F.9 corpus)** | IMPLEMENTED | `tests/factories/evidence_factories.py` | `tests/test_evidence_goldens.py` |
| **Oversized Bundle** | IMPLEMENTED | `tests/factories/evidence_factories.py` | `tests/test_evidence_goldens.py` |
| **Frozen JSON Fixtures** | COMMITTED | `tests/fixtures/evidence/*.json` (6 files) | — |

#### Key facts
- **Six named golden bundles** cover all §F.3 gap situations: no contrary evidence, capability unavailable, capability not supported, observation degraded, window truncated, not retained, item budget truncated, recurrence unanswerable.
- **§F.9 Red-team corpus (all 14 entries)** injected as raw slot values in the adversarial bundle; every value is confirmed wrapped in `quoted_data` double-quote delimiters by the package builder.
- **Oversized fixture** records `measured_chars` and `cap` so `test_oversized_golden_raises_with_exact_message` can verify both appear in the error message.
- **Test layer clarification**: `quoted_data()` at the package/evidence layer wraps untrusted values; CORTEX_DATA/fence token neutralization is the responsibility of `sanitize_for_prompt()` in P5.6 (the prompt-assembly layer). The golden tests correctly assert the package-layer invariants only.
- **Machine-hygiene regex** tightened to `(?<![a-z])[A-Z]:/` to avoid false-positives on `http://` in the adversarial corpus fixture.
- **Factory module** (`tests/factories/evidence_factories.py`) exposes `make_candidate`, `make_gap`, `build_golden`, `FROZEN_CLOCK`, `FROZEN_CONFIG`, `OVERSIZED_CONFIG`, and `REDTEAM_CORPUS` so all subsequent tasks can build packages without hand-coding bundles.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 169 source files
pytest -q     → 753 passed, 8 deselected in 50.62s
pytest -m snapshot -v → 11 passed in 0.49s
```

### P5.3 — Reasoning Contracts, Provider Protocol, and `NullReasoner` `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Reasoning Domain Contracts** | IMPLEMENTED | `src/cortex_v1/reasoning/contracts.py` | `tests/test_reasoning_contracts.py` |
| **Reasoning Provider Protocol** | IMPLEMENTED | `src/cortex_v1/reasoning/contracts.py` | `tests/test_reasoning_contracts.py` |
| **NullReasoner Implementation** | IMPLEMENTED | `src/cortex_v1/reasoning/providers/null.py` | `tests/test_null_reasoner.py` |
| **Provider Package Exports** | UPDATED | `src/cortex_v1/reasoning/providers/__init__.py` | `tests/test_null_reasoner.py` |
| **Reasoning Package Exports** | UPDATED | `src/cortex_v1/reasoning/__init__.py` | `tests/test_reasoning_contracts.py` |

#### Key facts
- **Contracts (§F.4)**: `ReasoningClaim`, `ReasoningIntegrity`, `ReasoningResponse`, `ReasoningRequest`, `ProviderProbeResult`, `ProviderRawResult`, and `ReasoningProvider` protocol defined with strict invariants.
- **Ordinal Confidence Invariant**: Float confidence forbidden; only `none`, `low`, `medium`, `high` strings accepted on `ReasoningClaim`.
- **Citations Invariant**: All claims and conclusions cited in `ReasoningResponse` must be keys in `package_index` (mapping package-local ordinals `ev-0001` .. `ev-NNNN` to store IDs).
- **NullReasoner Provider (§F.4, §C.8)**: Pure-function deterministic provider wrapping Phase 4 explanation engine with zero I/O; `probe()` returns `AVAILABLE` with `provider_id == "null"`; `model_status` is `DISABLED`; `CONCLUSION` is unreachable (max claim level emitted is `CORRELATED`).
- **Graceful Degradation**: All-gaps packages produce `evidence_state == INSUFFICIENT` and `conclusion == None`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 170 source files
pytest -q     → 780 passed, 8 deselected in 50.69s
pytest tests/test_reasoning_contracts.py tests/test_null_reasoner.py -v → 26 passed in 0.49s
```

### P5.4 — Response Schema, Strict Parser, and the One-Retry Loop `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Response Wire Schema & Fingerprint** | IMPLEMENTED | `src/cortex_v1/reasoning/schema.py` | `tests/test_response_parser.py` |
| **Strict JSON Parser & Rejection Engine** | IMPLEMENTED | `src/cortex_v1/reasoning/parser.py` | `tests/test_response_parser.py` |
| **One-Retry Feedback Loop Formatter** | IMPLEMENTED | `src/cortex_v1/reasoning/parser.py` | `tests/test_response_parser.py` |
| **Reasoning Package Exports** | UPDATED | `src/cortex_v1/reasoning/__init__.py` | `tests/test_response_parser.py` |

#### Key facts
- **Wire Schema (§F.5.1)**: `RESPONSE_JSON_SCHEMA` defines exact camelCase shape (`evidenceState`, `observedFacts`, `correlations`, `hypotheses`, `conclusion`, `missingEvidence`, `recommendedInvestigations`) with `additionalProperties: False` at every level.
- **Strict Bounds & Parser Limits (§F.5.2)**:
  - Max input size: 262,144 bytes (`INPUT_TOO_LARGE`).
  - Max nesting depth: 6 levels (`DEPTH_EXCEEDED`).
  - Max statement length: 600 chars; other strings: 200 chars (`STRING_TOO_LONG`).
  - Array limits: observedFacts $\le 12$, correlations $\le 8$, hypotheses $\le 5$, missingEvidence $\le 10$, recommendedInvestigations $\le 5$, evidenceIds 1..8 (`ARRAY_TOO_LONG` / `MISSING_EVIDENCE_IDS`).
  - JSON parse hooks reject `NaN`, `Infinity` (`NON_FINITE_NUMBER`), floats (`FLOAT_NOT_ALLOWED`), duplicate keys (`DUPLICATE_KEY`), trailing content (`TRAILING_CONTENT`), markdown code fences (`NOT_BARE_JSON`), and unknown keys (`UNKNOWN_KEY`).
- **No Dicts / No Any Leakage**: Output is either a strictly typed `ParsedResponse` or a typed `ParseRejection`.
- **One-Retry Loop (§F.5.3)**: `render_retry_feedback` renders only machine reason code, field path, and detail without leaking raw responses, examples, or hints.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 170 source files
pytest -q     → 801 passed, 8 deselected in 48.03s
pytest tests/test_response_parser.py -v → 21 passed in 0.48s
```

### P5.5 — `ClaimValidator`: Grounding, Unknown-ID Deletion, and the Causal-Upgrade Gate `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Claim Grounding & Validation Engine** | IMPLEMENTED | `src/cortex_v1/reasoning/claims.py` | `tests/test_claim_validator.py` |
| **Causal-Upgrade Gate (§F.7, ADR-029)** | IMPLEMENTED | `src/cortex_v1/reasoning/claims.py` | `tests/test_claim_validator.py` |
| **Language Discipline Lint (§H.1)** | IMPLEMENTED | `src/cortex_v1/reasoning/claims.py` | `tests/test_claim_validator.py` |
| **Reasoning Package Exports** | UPDATED | `src/cortex_v1/reasoning/__init__.py` | `tests/test_claim_validator.py` |

#### Key facts
- **Grounding Pipeline (§F.6)**: Strictly ordered 6-step grounding flow (`drop unknown IDs → drop zero-reference claims → downgrade unreferenced conclusion → apply causal gate → apply policy capping → run §H language lint`).
- **Accounting & Integrity (§F.4)**: `ReasoningIntegrity` accurately records all `dropped_unknown_evidence_id`, `dropped_no_surviving_reference`, `dropped_language_violation`, `downgraded_no_reference`, `downgraded_causal_unsupported`, and `downgraded_by_policy`.
- **Causal-Upgrade Gate (§F.7, ADR-029)**: `CONCLUSION` is reachable strictly if and only if all 5 deterministic preconditions are satisfied:
  1. Multiple evidence kinds ($\ge 2$) cited (`CAP_CAUSAL_UNSUPPORTED`).
  2. Strong correlation score ($\ge 10$) (`CAP_CAUSAL_WEAK_CORRELATION`).
  3. Recurrence seen count $\ge 3$ (`CAP_CAUSAL_NOT_RECURRENT`).
  4. All cited references resolved without error (`CAP_CAUSAL_UNRESOLVED_REFERENCE`).
  5. No blinding capability gaps present in package (`CAP_CAUSAL_CAPABILITY_GAP`).
- **§H.1 Language Discipline**: Drops claims containing forbidden causal words (`because`, `caused`), certainty words (`definitely`, `proves`), remedial instructions (`you should`, `will fix`), security diagnoses (`malware`, `attack`), and percentage confidence literals.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 170 source files
pytest -q     → 817 passed, 8 deselected in 51.04s
pytest tests/test_claim_validator.py -v → 16 passed in 0.48s
```

### P5.6 — Prompt Assembly and Injection Defence `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Prompt Assembly & Fencing Engine** | IMPLEMENTED | `src/cortex_v1/reasoning/prompt.py` | `tests/test_prompt_assembly.py` |
| **Untrusted Data Sanitizer & Neutralizer** | IMPLEMENTED | `src/cortex_v1/reasoning/prompt.py` | `tests/test_prompt_assembly.py` |
| **Red-team Corpus (14 entries)** | COMMITTED DATA | `tests/fixtures/redteam/corpus.json` | `tests/redteam/test_prompt_injection.py` |
| **Reasoning Package Exports** | UPDATED | `src/cortex_v1/reasoning/__init__.py` | `tests/test_prompt_assembly.py` |

#### Key facts
- **Ordered Prompt Structure (§F.8.1)**: Assembles exact byte-frozen sections (`[1] SYSTEM_INSTRUCTION`, `[2] TASK`, `[3] ALLOWED_VOCABULARY`, `[4] RESPONSE_SCHEMA`, `[5] EVIDENCE`, `[6] GAPS`, `[7] OUTPUT_RULES`, plus optional appended `RETRY_FEEDBACK`).
- **Dynamic Fence Delimiters (§F.8.2)**: `fence_delimiter(package)` derives 12-char hex from `package.fingerprint[:12]`, quarantining every untrusted slot in `<<<CORTEX_DATA:{delim} id={id} field={k}>>> ... <<<CORTEX_END:{delim}>>>`.
- **`sanitize_for_prompt()` Pipeline (§F.8.3)**:
  1. NFC normalization.
  2. C0/C1 control characters stripped.
  3. Bidi and invisible controls dropped.
  4. Literal `<<<` / `>>>` neutralised to `[FENCE]`.
  5. Tokens `CORTEX_DATA` / `CORTEX_END` neutralised to `[TOKEN]`.
  6. Unicode angle-bracket homoglyphs (`＜`, `＞`, `«`, `»`, `‹`, `›`, `❮`, `❯`) replaced with `?`.
  7. Whitespace collapsed.
  8. Strings capped with exact `…[+N chars]` dropped suffix and reported in `SanitizeStats`.
- **Red-Team Verification (§F.9)**: All 14 corpus entries tested for both prompt safety (no malicious token escapes fence) and grounding safety (injection-compliant outputs blocked with zero unsupported claims and zero actions).

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 170 source files
pytest -q     → 855 passed, 8 deselected in 49.32s
pytest tests/test_prompt_assembly.py tests/redteam/test_prompt_injection.py -v → 38 passed in 0.53s
```

### P5.7 — `OllamaProvider` on stdlib `urllib` `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Ollama Client on stdlib `urllib`** | IMPLEMENTED | `src/cortex_v1/reasoning/providers/ollama.py` | `tests/test_ollama_provider.py` |
| **Recorded Provider for Golden Fixtures** | IMPLEMENTED | `src/cortex_v1/reasoning/providers/recorded.py` | `tests/test_ollama_provider.py` |
| **Model Response Sample Fixture** | CREATED | `tests/fixtures/model_responses/sample.json` | `tests/test_ollama_provider.py` |
| **Providers Package Exports** | UPDATED | `src/cortex_v1/reasoning/providers/__init__.py` | `tests/test_ollama_provider.py` |

#### Key facts
- **Loopback Enforcement (§F.13.5)**: `OllamaProvider.__init__` strictly asserts the endpoint host is a loopback address (`127.0.0.1`, `localhost`, `::1`); any non-loopback address raises `ValueError` at construction.
- **Probe Mapping (§F.12)**: `probe()` inspects local server `/api/tags` and maps outcomes to `ModelStatus` (`NOT_CONFIGURED` if model name empty, `UNREACHABLE` on network error, `MODEL_MISSING` on 404 or digest mismatch, `AVAILABLE` on match).
- **Inference with Monotonic Deadlines & Read Cap (§F.12, §F.13.2)**: `infer(...)` executes single-attempt inference using monotonic deadline, enforces `Accept-Encoding: identity` (refuses compressed payloads), and bounds response read to 256 KiB (`max_response_bytes`).
- **`RecordedProvider`**: In-memory and fixture-backed provider serving frozen responses keyed by package fingerprint without network access.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 172 source files
pytest -q     → 869 passed, 8 deselected in 54.37s
pytest tests/test_ollama_provider.py -v → 12 passed in 6.12s
```

### P5.8 — Reasoning Worker and Persistence `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **SQLite Migration `0003_reasoning.sql`** | CREATED | `src/cortex_v1/core/storage/migrations/0003_reasoning.sql` | `tests/test_reasoning_worker.py` |
| **Reasoning Persistence Repository** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/reasoning_repository.py` | `tests/test_reasoning_worker.py` |
| **Reasoning Worker Thread** | IMPLEMENTED | `src/cortex_v1/reasoning/worker.py` | `tests/test_reasoning_worker.py` |
| **Reasoning Package Exports** | UPDATED | `src/cortex_v1/reasoning/__init__.py` | `tests/test_reasoning_worker.py` |

#### Key facts
- **Isolated Worker Thread (§F.10, §F.11)**: Dedicated background thread decoupled from the async event loop and collection pipeline, consuming requests from a bounded `queue.Queue(maxsize=config.queue_maxsize)`.
- **Bounded Queue & Rejection Policy**: When queue is saturated, increments `dropped_queue_full_count`, immediately returns `SubmitResult(accepted=False, reason="QUEUE_FULL")`, and writes request record to DB with `QUEUE_FULL` status.
- **Single-Attempt Retry & Grounding Pipeline**: Coordinates prompt rendering, primary inference, strict schema validation, single-attempt retry with structured error feedback, claim grounding with causal-upgrade gate, and atomic persistence.
- **Crash Safety & Graceful Draining**: Catches unexpected provider crashes to record `FAILED` status in DB without killing the thread. Graceful `stop()` drains in-flight inference and cancels remaining queued requests with `CANCELLED` status.
- **Recursion Detection**: Thread-local execution flag and `RecursionGuard` integration prevent accidental recursive reasoning invocations.
- **Storage Writer Exclusivity**: All database mutations strictly flow via `WriteUnit` batches submitted to `StorageWriter`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 173 source files
pytest -m storage -v → 83 passed, 800 deselected in 19.49s
pytest tests/test_reasoning_worker.py -v → 5 passed in 1.87s
pytest -q     → 875 passed, 8 deselected in 55.97s
```

### P5.9 — Reasoning API and CLI `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Reasoning API Handlers** | IMPLEMENTED | `src/cortex_v1/api/reason_handlers.py` | `tests/test_api_reason.py` |
| **API Router Dispatch & Docs** | UPDATED | `src/cortex_v1/api/routes.py`, `docs/API.md` | `tests/test_api_golden_responses.py` |
| **Reasoning Client Methods** | IMPLEMENTED | `src/cortex_v1/client/api_client.py` | `tests/test_api_reason.py` |
| **CLI `cortex reason` Command** | IMPLEMENTED | `src/cortex_v1/cli_commands/reason.py` | `tests/test_cli_reason.py` |
| **CLI `cortex model status` Command** | IMPLEMENTED | `src/cortex_v1/cli_commands/model.py` | `tests/test_cli_reason.py` |
| **CLI Commands Package Exports & Main** | UPDATED | `src/cortex_v1/cli_commands/__init__.py`, `src/cortex_v1/cli.py` | `tests/test_cli_reason.py` |

#### Key facts
- **Loopback Endpoints (§F.14)**: Added authenticated `POST /v1/reason`, `GET /v1/reason/{request_id}`, and `GET /v1/model/status`. Enforces range validation before package assembly and 503 `server_busy` / `QUEUE_FULL` error handling.
- **Client Interface (§F.14)**: `CortexClient.reason()`, `CortexClient.get_reason()`, and `CortexClient.model_status()` providing typed unwrap logic for the standard 2xx envelope.
- **CLI Commands (§F.14)**: `cortex reason --question-kind <kind> --from <ts> --to <ts> [--json]` renders epistemic glyphs, model attribution, degradation banners when using `NullReasoner`, and integrity summary lines. `cortex model status [--json]` displays probed provider and model metadata.
- **RFC-7807 Error Envelope & Security**: Strict input bounding, authentication verification, and non-loopback rejection preserved across all reasoning surfaces.

### P5.10 — Red-Team Suite and Reasoning Golden Scenarios `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Red-Team End-to-End Suite** | IMPLEMENTED | `tests/redteam/test_injection_end_to_end.py` | `tests/redteam/test_injection_end_to_end.py` |
| **Hallucinated Evidence Suite** | IMPLEMENTED | `tests/redteam/test_hallucinated_evidence.py` | `tests/redteam/test_hallucinated_evidence.py` |
| **Reasoning Scenarios Suite (12 scenarios)** | IMPLEMENTED | `tests/test_reasoning_scenarios.py` | `tests/test_reasoning_scenarios.py` |
| **Evidence State & Gap Bounding** | ENFORCED | `src/cortex_v1/reasoning/claims.py` | `tests/test_reasoning_scenarios.py` |

#### Key facts
- **14 Red-Team Injections (§F.9)**: Tested against all 14 entries in `tests/fixtures/redteam/corpus.json` verifying prompt fence containment and neutralizing compliant-with-the-injection adversarial model responses.
- **Hallucinated Evidence Rejection (§F.6, §F.9)**: Verified deletion and counter tracking for unknown evidence IDs (`ev-0099`, `ev-9999`), deletion of claims left with zero valid references, and downgrade of unreferenced conclusions.
- **12 Golden Scenarios (§F.16)**: Validated all 12 required scenarios end-to-end against `RecordedProvider`, including multi-precondition `CONCLUDED` causality gating, capability/recurrence downgrade caps, forbidden language drops (`because`, etc.), float confidence rejection, and markdown code fence rejection.
- **Package Gap Bounding**: Enforced structural invariant in `validate_claims` ensuring model output cannot assert `evidenceState: "sufficient"` over a package with gaps and that all package gaps are preserved in `missing_evidence`.

### P5.11 — Recommendation Catalogue, Predicates, and Generator `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Recommendation Contracts** | IMPLEMENTED | `src/cortex_v1/recommendations/contracts.py` | `tests/test_recommendation_catalogue.py` |
| **Recommendation Templates Registry** | EXTENDED | `src/cortex_v1/presentation/templates.py` | `tests/test_recommendation_catalogue.py` |
| **Recommendation Predicates** | IMPLEMENTED | `src/cortex_v1/recommendations/predicates.py` | `tests/test_recommendation_generator.py` |
| **Closed Recommendation Catalogue** | IMPLEMENTED | `src/cortex_v1/recommendations/catalogue.py` | `tests/test_recommendation_catalogue.py` |
| **Deterministic Recommendation Generator** | IMPLEMENTED | `src/cortex_v1/recommendations/generator.py` | `tests/test_recommendation_generator.py` |
| **Recommendations Module Exports** | IMPLEMENTED | `src/cortex_v1/recommendations/__init__.py` | `tests/test_recommendation_generator.py` |

#### Key facts
- **Model-Free Guarantee (§F.10)**: `generate_recommendations` takes `EvidencePackage` and config only, strictly validated with AST import scan proving zero imports of model reasoning/parser modules.
- **Closed Catalogue**: Shipped 8 non-mutating entries (`INVESTIGATE` and `SAFE_DIAGNOSTIC` only), zero `REVERSIBLE_CHANGE` or `DESTRUCTIVE` entries. All 8 template texts strictly pass §H language discipline lint.
- **Total Deterministic Selection Algorithm**:
  1. Predicate matching across package items.
  2. Prerequisite capability gap filtering (e.g. `process_inspection`).
  3. Minimum confidence band gating.
  4. Weak-evidence rule: `low` or `none` band yields `INVESTIGATE` only.
  5. Staleness detection and tagging.
  6. Total deterministic sort order `(risk_tier_order, -evidence_strength, recommendation_id.value)`.
  7. Truncation to `max_results`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 176 source files
pytest tests/test_recommendation_catalogue.py tests/test_recommendation_generator.py -v → 13 passed in 0.69s
pytest -m redteam -v   → 17 passed, 919 deselected in 1.44s
pytest -m reasoning -v → 121 passed, 815 deselected in 11.85s
pytest -m storage -v   → 83 passed, 853 deselected in 19.46s
pytest -m api -v       → 5 passed, 931 deselected in 5.05s
pytest -m snapshot -v  → 11 passed, 925 deselected in 2.10s
pytest -m integration -v → 5 passed, 931 deselected in 9.20s
pytest -q              → 928 passed, 8 deselected in 64.41s
```

### P5.12 — Recommendation Persistence, API, CLI and TUI `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Migration 0004 Schema** | IMPLEMENTED | `src/cortex_v1/core/storage/migrations/0004_recommendations.sql` | `tests/test_repo_recommendations.py` |
| **Recommendation Repository** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/recommendation_repository.py` | `tests/test_repo_recommendations.py` |
| **Recommendation HTTP API** | IMPLEMENTED | `src/cortex_v1/api/recommendation_handlers.py` | `tests/test_api_recommendations.py` |
| **API Routes & Client Extension** | UPDATED | `src/cortex_v1/api/routes.py`, `src/cortex_v1/client/api_client.py` | `tests/test_api_recommendations.py` |
| **CLI Recommendations Command** | IMPLEMENTED | `src/cortex_v1/cli_commands/recommendations.py` | `tests/test_cli_recommendations.py` |
| **TUI Recommendations Panel** | IMPLEMENTED | `src/cortex_v1/tui/panels/recommendations.py` | `tests/test_tui_recommendations.py` |

#### Key facts
- **Storage Schema & Persistence (§F.15.2)**: Shipped `0004_recommendations.sql` with table `recommendations` storing `recommendation_row_id`, `recommendation_id`, `request_id`, `created_at_utc` (strict 27-char length), `package_fingerprint`, `risk_tier`, `reversibility`, `template_id`, `slots_json`, `evidence_ids_json`, `confidence_band`, and `stale_after_utc`. Indices created on `(created_at_utc, recommendation_row_id)` and `(risk_tier, created_at_utc, recommendation_row_id)`.
- **RecommendationRepository**: Parameterized SQL queries (`?`), atomic batch insertion, and deterministic keyset pagination with `(created_at_utc, recommendation_row_id)` cursors. Filter support for `risk_tier` and `fresh_only`.
- **HTTP API Endpoints (§F.14)**: Added authenticated `GET /v1/recommendations` (supports `risk_tier`, `fresh_only`, `limit`, `cursor`) and `GET /v1/recommendations/{id}` with 404 RFC-7807 problem responses. Documented in `docs/API.md`. Added `CortexClient.list_recommendations()` and `get_recommendation()`.
- **CLI Commands (§F.14)**: Added `cortex recommendations list [--risk-tier <tier>] [--fresh-only] [--limit <n>] [--json]` and `cortex recommendations show <id> [--json]`. Renders tier glyphs, confidence bands, template-rendered headlines, cited evidence IDs, and visible `[STALE]` markers.
- **TUI Recommendations Panel**: `RecommendationsPanel` and `render_recommendation_line` adhering to strict architectural boundary (pure presentation, zero `sqlite3` or storage imports, tested against AST boundary linter).
- **Windows UNC Handling**: Fixed `StorageEngine.__init__` to avoid calling `Path.resolve()` on UNC paths before `_validate_path` can reject them.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 181 source files
pytest tests/test_repo_recommendations.py tests/test_api_recommendations.py tests/test_cli_recommendations.py tests/test_tui_recommendations.py -v → 10 passed in 3.03s
pytest -m storage -v   → 86 passed, 865 deselected in 12.47s
pytest -m api -v       → 7 passed, 944 deselected in 5.07s
pytest -m reasoning -v → 143 passed, 808 deselected in 11.81s
pytest -q              → 943 passed, 8 deselected in 64.09s
```

### P5.13 — Action Contracts, Allowlisted Registry, and Default-Deny Policy Engine `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Action Contracts** | IMPLEMENTED | `src/cortex_v1/actions/contracts.py` | `tests/test_action_policy.py` |
| **Action Registry** | IMPLEMENTED | `src/cortex_v1/actions/registry.py` | `tests/test_action_registry.py` |
| **Notify Handler** | IMPLEMENTED | `src/cortex_v1/actions/handlers/notify.py` | `tests/test_action_registry.py` |
| **Diagnostic Collect Handler** | IMPLEMENTED | `src/cortex_v1/actions/handlers/diagnostic_collect.py` | `tests/test_action_registry.py` |
| **Default-Deny Policy Engine** | IMPLEMENTED | `src/cortex_v1/actions/policy.py` | `tests/test_action_policy.py` |
| **Actions Package Exports** | IMPLEMENTED | `src/cortex_v1/actions/__init__.py` | `tests/test_phase5_scaffolding.py` |

#### Key facts
- **Action Origin & Proposal Guarantees (§F.11)**: `ActionProposal.__post_init__` strictly raises `ValueError` if `origin` is not `ActionOrigin.DETERMINISTIC_POLICY` (rejecting `MODEL` and `USER` origins at construction). `ActionProposal.as_payload()` generates canonical deterministic dictionary for SHA-256 fingerprinting.
- **Pure Default-Deny Policy Engine (`evaluate_policy`)**: Pure function with zero I/O, zero sockets, and zero clock reads. Evaluates explicit 10-step conjunction:
  1. `config.enabled` (`POLICY_DISABLED`)
  2. `registry.has_handler(proposal.action_type)` (`NO_HANDLER`)
  3. `proposal.risk_tier in config.permitted_risk_tiers` (`RISK_TIER_NOT_PERMITTED`)
  4. `proposal.evidence_band >= min_band` (`INSUFFICIENT_EVIDENCE`)
  5. `proposal.actor in config.actor_allowlist` (`ACTOR_NOT_ALLOWED`)
  6. `live_state.privilege_ok_for(proposal.action_type)` (`INSUFFICIENT_PRIVILEGE`)
  7. `not live_state.in_cooldown(proposal.action_type, target_key, now_utc)` (`COOLDOWN_ACTIVE`)
  8. `live_state.rate_budget_remaining(proposal.action_type, now_utc) > 0` (`RATE_LIMITED`)
  9. `proposal.risk_tier is RiskTier.INVESTIGATE or proposal.dry_run_completed` (`DRY_RUN_REQUIRED`)
  10. `live_state.target_resolves(proposal.target)` (`TARGET_NOT_RESOLVABLE`)
- **Closed Registry & Safe Handlers**: Only two action handlers exist:
  - `notify.v1` (`NotifyHandler`): Internal notification only; zero OS toasts, zero child processes, zero network requests.
  - `diagnostic_collect.v1` (`DiagnosticCollectHandler`): Strict filesystem containment via `Path.resolve().is_relative_to(output_dir.resolve())`, rejecting path traversal (`..` or outside absolute paths).
  - Mutating actions (`process.terminate.v1`, `service.restart.v1`, `config.write.v1`, `file.delete.v1`, `cache.clear.v1`) have NO handlers registered (`has_handler == False`).
- **Architectural Boundary**: Actions package imports `ConfidenceBand` from `presentation.epistemics` and has zero imports from `reasoning/`, adhering to `("actions", "reasoning")` boundary.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 183 source files
pytest tests/test_action_policy.py tests/test_action_registry.py -v → 18 passed in 0.74s
pytest -m reasoning -v → 161 passed, 810 deselected in 12.74s
pytest -q              → 963 passed, 8 deselected in 60.93s
```

### P5.14 — Approval Lifecycle, Execution, and Hash-Chained Audit `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Action Schema Migration 0005** | IMPLEMENTED | `src/cortex_v1/core/storage/migrations/0005_actions.sql` | `tests/test_repo_actions.py`, `tests/test_storage_schema.py` |
| **Approval Lifecycle** | IMPLEMENTED | `src/cortex_v1/actions/approval.py` | `tests/test_action_approval.py` |
| **Pre-Execution 5-Check Validator** | IMPLEMENTED | `src/cortex_v1/actions/approval.py` | `tests/test_action_approval.py` |
| **Action Executor** | IMPLEMENTED | `src/cortex_v1/actions/executor.py` | `tests/test_action_approval.py` |
| **Hash-Chained Audit Trail** | IMPLEMENTED | `src/cortex_v1/actions/audit.py` | `tests/test_action_audit.py` |
| **Action Repository** | IMPLEMENTED | `src/cortex_v1/core/storage/repositories/action_repository.py` | `tests/test_repo_actions.py`, `tests/test_action_audit.py` |

#### Key facts
- **Storage Migration 0005 (`0005_actions.sql`)**: Creates tables `action_proposals`, `action_approvals`, `action_executions`, and `action_audit` along with secondary index lookups (`idx_action_proposals_created`, `idx_action_approvals_proposal`, `idx_action_executions_proposal`, `idx_action_audit_proposal`).
- **Cryptographic Approval Binding (§F.12.1)**: `proposal_fingerprint` computes deterministic SHA-256 over canonical proposal payload JSON. `issue_approval` constructs single-use token bound to fingerprint, approver identity, and issuance timestamp with configurable TTL.
- **Strict 5-Check Pre-Execution Validation (§F.12.2)**: Evaluates checks in exact specified order:
  1. `APPROVAL_NOT_FOUND`: Constant-time token match via `hmac.compare_digest`.
  2. `APPROVAL_CONSUMED`: Rejection if `consumed_at_utc` is not NULL.
  3. `APPROVAL_EXPIRED`: Rejection if current time exceeds `expires_at_utc`.
  4. `APPROVAL_FINGERPRINT_MISMATCH`: Constant-time hash comparison between approval and current proposal payload.
  5. `AUTHORIZATION_VOID`: Live state re-evaluation via `evaluate_policy(...)` ensuring target still resolves to identical identity.
- **Single-Transaction Consumption**: `ActionRepository.consume_approval_and_record_execution` atomically sets `consumed_at_utc` and records `ActionExecutionRecord` within a single SQLite transaction.
- **Tamper-Evident Hash Chain Audit (§F.12.3)**: `calculate_entry_hash` produces SHA-256 over `(prev_hash + canonical_json(entry_data))`. First entry uses `GENESIS_HASH` (`"0" * 64`). `verify_audit_chain` pinpoints the exact sequence number of any tampered entry. AST scan confirms zero `UPDATE` or `DELETE` statements on `action_audit`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 184 source files
pytest tests/test_action_approval.py tests/test_action_audit.py tests/test_repo_actions.py tests/test_storage_schema.py -v → 18 passed in 1.28s
pytest -m storage -v   → 89 passed, 898 deselected in 18.41s
pytest -m reasoning -v → 161 passed, 810 deselected in 12.74s
pytest -q              → 979 passed, 8 deselected in 59.14s
```

### P5.15 — Action Surfaces and Architecture Proof `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Action API Handlers** | IMPLEMENTED | `src/cortex_v1/api/action_handlers.py` | `tests/test_api_actions.py` |
| **Action CLI Commands** | IMPLEMENTED | `src/cortex_v1/cli_commands/actions.py` | `tests/test_cli_actions.py` |
| **Actions TUI Panel** | IMPLEMENTED | `src/cortex_v1/tui/panels/actions.py` | `tests/test_tui_actions.py` |
| **Architecture Boundary Tests** | IMPLEMENTED | `tests/test_architecture_boundaries.py` | `tests/test_architecture_boundaries.py` |
| **CLI Dispatch Integration** | IMPLEMENTED | `src/cortex_v1/cli.py` | `tests/test_cli_actions.py` |

#### Key facts
- **Action HTTP API Routes (§F.14, ADR-033)**:
  - `POST /v1/actions/preview`: Generates deterministic proposal preview and evaluates policy without execution, displaying denial reason even when `actions.enabled = false`.
  - `POST /v1/actions/{proposal_id}/approve`: Enforces ADR-033 local confirmation requirement. When `actions.allow_api_approval = false` or `X-Cortex-Approval-Confirm` HMAC signature is invalid, strictly returns 403 `approval_requires_local_confirmation`.
  - `POST /v1/actions/{proposal_id}/execute`: Executes approved proposals after re-validating the 5 pre-execution checks (§F.12.2). Returns 409 on token failure or void authorization.
  - `GET /v1/actions`: Lists recent action proposals with pagination.
  - `GET /v1/actions/{id}`: Returns proposal, full audit trail, and cryptographic hash chain verification result.
- **CLI Commands (`cortex action`)**:
  - `cortex action list [--limit <n>] [--json]`: Lists proposals with risk tier glyphs.
  - `cortex action show <proposal_id> [--json]`: Displays proposal details and audit verification badge.
  - `cortex action approve <proposal_id> --confirm`: Issues local approval token requiring explicit `--confirm` flag.
  - `cortex action execute <proposal_id> --token <token>`: Executes action proposal via approval token.
- **TUI Presentation Panel (`ActionsPanel`)**:
  - Pure presentation renderer with tier glyphs (`●`, `◈`, `▲`, `■`) and evidence citations, maintaining complete isolation from SQLite and storage modules.
- **Formal Architecture Proof (§F.17)**:
  1. **Transitive Forbidden Edges**: AST test proves `actions` never imports `reasoning`, `reasoning` never imports `actions`, and `recommendations` never imports model reasoning components.
  2. **Forbidden Modules and Calls**: AST scan asserts zero imports of `subprocess`, `pickle`, `ctypes` and zero calls to `eval`, `exec`, `compile`, or `__import__` in all new packages.
  3. **No Dynamic String Dispatch**: Registry lookups use `ActionType` enum keys rather than derived string paths.
  4. **The Fuzz Proof**: 500 adversarial/injection responses processed through the reasoning pipeline produced exactly `0` rows in `action_proposals` and `0` rows in `action_executions`.

#### Verification Output
```text
ruff check .  → All checks passed!
mypy src      → Success: no issues found in 187 source files
pytest tests/test_architecture_boundaries.py tests/test_api_actions.py tests/test_cli_actions.py tests/test_tui_actions.py -v → 14 passed in 1.93s
pytest -m reasoning -v → 179 passed, 825 deselected in 13.31s
pytest -q              → 996 passed, 8 deselected in 58.31s
```

### P5.16 — Scenarios A–J, Soak, Benchmarks, Documentation, Exit Gate, `v1.0.0` `[COMPLETED]`

| Component | Status | Source Path | Test Path |
|---|---|---|---|
| **Master Scenarios A–J** | IMPLEMENTED | `tests/test_master_scenarios.py` | `tests/test_master_scenarios.py` |
| **12-Hour Soak Simulation** | IMPLEMENTED | `tests/test_soak_benchmarks.py` | `tests/test_soak_benchmarks.py` |
| **Reasoning Documentation** | IMPLEMENTED | `docs/REASONING.md` | — |
| **Actions Documentation** | IMPLEMENTED | `docs/ACTIONS.md` | — |
| **Security Architecture Guide** | IMPLEMENTED | `docs/SECURITY.md` | — |
| **Changelog & Tag** | IMPLEMENTED | `CHANGELOG.md` | — |

#### Key facts
- **Master Scenarios A–J (§F.16)**:
  - Scenario A: Multi-kind evidence, high correlation (11), recurrence (4) -> `CONCLUDED` (`ClaimLevel.CONCLUSION`).
  - Scenario B: Recurrence missing -> `HYPOTHESIS` with `CAP_CAUSAL_NOT_RECURRENT`.
  - Scenario C: Single evidence kind -> `HYPOTHESIS` with `CAP_CAUSAL_UNSUPPORTED`.
  - Scenario D: Weak correlation (< 10) -> `HYPOTHESIS` with `CAP_CAUSAL_WEAK_CORRELATION`.
  - Scenario E: Model cites non-existent ID (`ev-0099`) -> ungrounded claim dropped, `dropped_unknown_evidence_id == 1`.
  - Scenario F: Model cites only invalid IDs -> 0 claims, `evidence_state == INSUFFICIENT`.
  - Scenario G: Package gaps present -> model cannot falsely assert sufficient.
  - Scenario H: Model writes forbidden causal phrase ("because") -> claim dropped, `dropped_language_violation == 1`.
  - Scenario I: Controlled action full lifecycle -> default-deny, proposal fingerprinting, 5-check revalidation, single-use token consumption, and tamper-evident hash-chained audit.
  - Scenario J: Weak evidence -> closed catalogue generates strictly `RiskTier.INVESTIGATE` recommendations.
- **12-Hour Soak Benchmark (§D.4)**:
  - 144 consecutive 5-minute reasoning queries run end-to-end against a stepping clock with zero memory leaks, bounded SQLite growth, and PRAGMA integrity verification `ok`.
- **Phase 5 Documentation & ADRs**:
  - `docs/REASONING.md`: Complete architecture guide for evidence packaging, prompt assembly, and 4-layer grounding.
  - `docs/ACTIONS.md`: Complete architecture guide for action default-deny policies, allowlisted registry, approvals, and hash-chain audits.
  - `docs/SECURITY.md`: Invariant proofs, threat modeling, injection defense, and AST boundary test specifications.
  - `CHANGELOG.md`: Detailed changelog for `v1.0.0`.
  - ADR-026 through ADR-033: Fully drafted in `docs/adr/`.

---

## 🏁 Phase 5 Exit Gate Evaluation (§L — All Criteria MET)

| Exit Gate Criterion | Status | Evidence / Verification Path |
|---|---|---|
| 1. Code Quality & Typing Clean | **MET** | `ruff check .` clean, `mypy src` clean across 187 source files. |
| 2. Full Test Suite Green | **MET** | `pytest -q` -> **1,007 passed**, 8 deselected in 62.34s. |
| 3. Marked Test Suites Green | **MET** | `reasoning`, `storage`, `api`, `actions`, `snapshot`, `redteam`, `tui`, `integration` all green (334 passed). |
| 4. Phase 1–4 Compatibility | **MET** | All Phase 1–4 tests pass unmodified. |
| 5. Zero-Model Degradation | **MET** | `NullReasoner` handles missing/hung model with structured fallback banners. |
| 6. 12 Reasoning Scenarios | **MET** | `tests/test_reasoning_scenarios.py` (12 byte-frozen scenarios passed). |
| 7. Closed Catalogue & Weak Evidence Rule | **MET** | `tests/test_recommendation_catalogue.py`, `tests/test_recommendation_generator.py` passed. |
| 8. Controlled Actions Safety | **MET** | `tests/test_action_policy.py`, `tests/test_action_registry.py`, `tests/test_action_approval.py`, `tests/test_action_audit.py` passed. |
| 9. Formal Architecture AST Proofs | **MET** | `tests/test_architecture_boundaries.py` passed (0 forbidden edges, 0 dangerous imports, 500-sample fuzz proof passed). |
| 10. Master Scenarios A–J & Soak | **MET** | `tests/test_master_scenarios.py`, `tests/test_soak_benchmarks.py` passed. |
| 11. Security & Subsystem Docs | **MET** | `docs/REASONING.md`, `docs/ACTIONS.md`, `docs/SECURITY.md`, `docs/API.md`, `CHANGELOG.md` created. |
| 12. Version Tag | **MET** | Cortex `v1.0.0` tagged and verified. |








