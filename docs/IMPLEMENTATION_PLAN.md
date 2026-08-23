# Cortex Implementation Plan

This document defines the roadmap and atomic milestones for Cortex.

---

## Phase 1 — Foundation, Snapshot Contracts, Capability Gating & The Five Observers

### P1.0 — Test Suite Unblocking & Foundation Cleanup `[COMPLETED]`
- **Scope**: Fix syntax errors in `adapters.py`, import paths, package structure, and discoverability.
- **Acceptance Criteria**: `pytest -q` runs and passes all initial unit tests.

### P1.0b — Architecture Decision Records `[COMPLETED]`
- **Scope**: Document core architectural decisions for measurement strategy and resource footprint.
- **Deliverables**:
  - `docs/adr/ADR-011-psutil-first.md`: psutil-first approach, boundary rules, first-sample handling.
  - `docs/adr/ADR-012-split-resource-budget.md`: resource budget targets for idle collector.

### P1.1 — Immutable Snapshot Contracts `[COMPLETED]`
- **Scope**: Strict snapshot dataclasses with explicit types, units, ranges, and no default parameters.
- **Deliverables**:
  - `core/snapshots.py`: `CpuSnapshot`, `MemorySnapshot`, `ProcessSnapshot`, `ProcessEntry`, `NetworkSnapshot`, `NicCounters`, `ConnectionInfo`, `DiskSnapshot`, `DiskVolumeCounters`.
  - `tests/test_snapshots.py`: Fabrication guards, omission type tests, PID reuse tests.

### P1.2 — ObservationResult Hardening `[COMPLETED]`
- **Scope**: Result envelope with construction-time invariant validation preventing fabricated metrics.
- **Deliverables**:
  - `core/contracts.py`: `ObservationResult[T]`, `ObservationStatus`, `CapabilityStatus`, `ObservationQuality`.
  - `tests/test_observation_result.py`: Invariant enforcement tests.

### P1.3 — Host Capability Probe `[COMPLETED]`
- **Scope**: Evaluate host OS and elevation before attempting metric collection.
- **Deliverables**:
  - `core/capability_probe.py`: `CapabilityProbe`, `CapabilityProbeResult`.
  - `tests/test_capability_probe.py`: Coverage of all `Capability` enum variants.

### P1.4 — Clock Abstractions & Virtual-Time Scheduler `[COMPLETED]`
- **Scope**: Injectable time and random primitives; deterministic, jittered scheduler with exponential backoff.
- **Deliverables**:
  - `core/clock.py`: `Clock`, `SystemClock`, `ManualClock`, `RandomGenerator`, `SystemRandom`, `DeterministicRandom`.
  - `core/scheduler.py`: `ObservationScheduler`, `ObserverHealth`, `compute_exponential_backoff`.
  - `tests/test_scheduler.py`: Virtual-time execution of all scheduling scenarios.
  - `tests/test_lint_no_forbidden_calls.py`: AST lint enforcing zero forbidden time/random calls.

### P1.5 — The Five Observers & PsutilSystemAdapter `[COMPLETED]`
- **Scope**: Implement `BaseObserver` and 5 domain observers with non-blocking threads and capability gating.
- **Deliverables**:
  - `core/adapters/errors.py`: Exception taxonomy.
  - `core/observers/base.py`: Isolation via `asyncio.to_thread`, sequence tracking, status derivation.
  - `core/observers/`: `CpuObserver`, `MemoryObserver`, `ProcessObserver`, `NetworkObserver`, `DiskObserver`.
  - `core/adapters/`: `PsutilSystemAdapter`, `MockSystemAdapter`.
  - `tests/test_lint_observers.py`: AST lint enforcing that no observer module imports `psutil`.
  - `tests/test_adapters_psutil.py`: Real-system integration tests.

### P1.6 — DI Wiring, Operator CLI & Continuity `[COMPLETED]`
- **Scope**: Complete DI bootstrap, operator CLI surface, failure isolation, and live validation.
- **Deliverables**:
  - `core/bootstrap.py`: Full DI registration of observers, scheduler, probe, adapter, and clock.
  - `cli.py`: `cortex doctor` and `cortex status` with human and `--json` outputs.
  - `tests/test_failure_isolation.py`, `tests/test_fabrication_guards.py`.
  - `docs/`: Implementation plan, status, and handoff documents.

---

## Phase 2 — Event Backbone & Detection (v0.2.0)

### P2.0 — Baseline Verification & Phase 2 Scaffolding `[COMPLETED]`
- **Scope**: Prove Phase 1 is green, create empty importable package skeletons, write ADRs.
- **Deliverables**:
  - `src/cortex_v1/core/events/__init__.py`: Empty events package.
  - `src/cortex_v1/core/detection/__init__.py`: Empty detection package.
  - `docs/adr/ADR-014-event-bus-overflow-policy.md`: Two-lane bus design decision.
  - `docs/adr/ADR-015-detection-confidence-and-language.md`: Ordinal confidence + language discipline.

### P2.1 — Event Envelope, Typed Payloads, Canonical Serialization, Deterministic IDs `[COMPLETED]`
- **Scope**: Versioned, immutable, provenance-carrying event type with typed payloads and deterministic serialization.
- **Deliverables**:
  - `core/events/envelope.py`: `Event[TPayload]`, `EventType`, `EventLane`, registries.
  - `core/events/payloads.py`: 7 typed payload dataclasses.
  - `core/events/serialization.py`: `canonical_json`, `fingerprint`.
  - `core/events/ids.py`: `IdGenerator` protocol, `Uuid5IdGenerator`, `SequentialIdGenerator`.
  - Tests: `test_event_envelope.py`, `test_event_serialization.py`, `test_event_ids.py`.

### P2.2 — Bounded Two-Lane Event Bus with Subscriber Isolation `[COMPLETED]`
- **Scope**: Bus impossible to overflow silently or stall with one bad subscriber.
- **Deliverables**:
  - `core/events/bus.py`: `EventBus`, `BusStatsSnapshot`, `OverflowPolicy`, `SubscriptionOptions`.
  - `core/events/subscriber_queue.py`: `_SubscriberQueue` with coalescing.
  - Tests: `test_event_bus.py`, `test_subscriber_queue.py`.

### P2.3 — Observation → Event Promotion Pipeline `[COMPLETED]`
- **Scope**: Turn `ObservationResult[T]` into events with hysteresis and counter-reset handling.
- **Deliverables**:
  - `scheduler.py`: One minimal extension (optional result sink protocol).
  - `core/events/pipeline.py`: Result-to-event routing.
  - `core/events/promoters/`: 5 domain promoters + base protocol.
  - `core/events/metric_series.py`: Bounded ring buffer.
  - Tests: `test_pipeline.py`, `test_promoters_*.py`, `test_metric_series.py`, `test_scheduler_result_sink.py`.

### P2.4 — Detection Contracts + Engine + Evidence Window `[COMPLETED]`
- **Scope**: Deterministic evaluation harness before any rule exists.
- **Deliverables**:
  - `core/detection/contracts.py`: `Severity`, `Confidence`, `Detection`, `EvidenceRef`.
  - `core/detection/window.py`: `EventWindow`.
  - `core/detection/engine.py`: `DetectionEngine`.
  - Tests: `test_detection_contracts.py`, `test_detection_window.py`, `test_detection_engine.py`.

### P2.5 — The Six Detectors `[COMPLETED]`
- **Scope**: Transparent deterministic rules with evidence, ordinal confidence, stated limitations.
- **Deliverables**:
  - `core/detection/rules/`: 6 rule modules + `__init__.py`.
  - Tests: `test_rule_*.py` (one per rule).

### P2.6 — Alert-Storm Suppression `[COMPLETED]`
- **Scope**: Duplicate suppression preserving recurrence counts.
- **Deliverables**:
  - `core/detection/suppression.py`.
  - Tests: `test_suppression.py`.

### P2.7 — Language Discipline Lint `[COMPLETED]`
- **Scope**: Automated test enforcing forbidden vocabulary in detection code.
- **Deliverables**:
  - `tests/test_lint_language_discipline.py`.

### P2.8 — Wiring, Operator CLI, Golden Replay Scenarios, Docs `[COMPLETED]`
- **Scope**: Phase 2 observable from terminal, provably replay-deterministic.
- **Deliverables**:
  - `core/bootstrap.py` (additive), `cli.py` (new subcommands).
  - `core/events/buffers.py`: Bounded in-memory rings.
  - `tests/golden/`: 6 scenarios.
  - `tests/test_golden_replay.py`, `tests/test_cli_phase2.py`, `tests/test_buffers.py`.
  - `docs/USER_GUIDE.md`, `docs/ARCHITECTURE.md`.

---

## Phase 2 Status: COMPLETED (v0.2.0)
All 9 tasks (P2.0–P2.8) are 100% complete and verified against all quality gates.

---

## Phase 3 — Memory: Episodes, Timeline & Replay (v0.3.0)

### P3.0 — Phase 2 Exit-Gate Verification, Surface Inventory & Scaffolding `[COMPLETED]`
- **Scope**: Verify Phase 2 exit gate, capture verbatim surface inventory in `PHASE2_SURFACE.md`, create storage/episodes/timeline/selfmon packages, and establish Phase 3 ADRs.
- **Deliverables**:
  - `src/cortex_v1/core/storage/__init__.py`, `core/episodes/__init__.py`, `core/timeline/__init__.py`, `core/selfmon/__init__.py`.
  - `docs/PHASE2_SURFACE.md`.
  - `docs/adr/ADR-016-sqlite-persistence-and-concurrency.md` to `ADR-019-self-monitoring-and-recursion-guard.md`.
  - `tests/test_phase2_surface_doc.py`.

### P3.1 — Storage Contracts, Time Format, Schema v1, Migration Runner `[COMPLETED]`
- **Scope**: Database schema, fixed-width UTC microsecond text format, schema v1 DDL, checksummed idempotent migrations.
- **Deliverables**:
  - `core/storage/contracts.py`, `core/storage/timeformat.py`, `core/storage/migrator.py`, `core/storage/errors.py`.
  - `core/storage/migrations/0001_initial.sql`.
  - `core/configuration.py` (additive `StorageConfig`).
  - Tests: `test_storage_timeformat.py`, `test_storage_schema.py`, `test_storage_migrator.py`.

### P3.2 — Storage Engine: Pragmas, Writer Thread, Read-Only Pool, Degraded Mode & Spill Buffer `[COMPLETED]`
- **Scope**: Thread-isolated single writer with bounded queue, thread-bound read connection pool, runtime thread-affinity guard, WAL pragmas, explicit bounded checkpoints, and degraded mode spill buffer.
- **Deliverables**:
  - `core/storage/engine.py`, `core/storage/writer.py`, `core/storage/readers.py`, `core/storage/checkpoint.py`.
  - Tests: `test_storage_engine.py`, `test_storage_writer.py`, `test_storage_readers.py`, `test_storage_checkpoint.py`, `test_storage_degraded.py`.

### P3.3 — Write Repositories: Capabilities, Observations, Events, Detections, Evidence Links & Runner Wiring `[COMPLETED]`
- **Scope**: Typed write repositories for all Cortex domain records; atomic event and detection link persistence; persistence subscriber and additive Phase 2 runner detection sink wiring.
- **Deliverables**:
  - `core/storage/repositories/`: `capabilities.py`, `observations.py`, `events.py`, `detections.py`, `health.py`.
  - `core/storage/persistence_subscriber.py`.
  - `core/replay.py` (additive `detection_sink` on `ReplayEngine.run`).
  - Tests: `test_repo_*.py`, `test_persistence_subscriber.py`, `test_runner_detection_sink.py`, `test_lint_no_sql_interpolation.py`.

### P3.4 — Retention, Rollup, Compaction & Evidence Integrity Guards `[COMPLETED]`
- **Scope**: Class-based retention pruning, raw-to-rollup observation compaction, minimum row floors, batch bounds, and non-cascade evidence reference guards.
- **Deliverables**:
  - `core/configuration.py` (`RetentionConfig`).
  - `core/storage/migrations/0002_observation_rollups.sql`.
  - `core/storage/retention.py`, `core/storage/rollup.py`, `core/storage/compaction.py`.
  - Tests: `test_retention.py`, `test_rollup.py`, `test_compaction.py`.

### P3.5 — Episode Contracts & Correlation Keys `[COMPLETED]`
- **Scope**: Episode domain contracts, deterministic identity-derived correlation keys, and construction-time invariant validations.
- **Deliverables**:
  - `core/episodes/contracts.py`, `core/episodes/correlation.py`.
  - Tests: `test_episode_contracts.py`, `test_episode_correlation.py`.

### P3.6 — Episode Engine: Merge, Timeout, Restart Recovery, Capacity & Linkage Repository `[COMPLETED]`
- **Scope**: In-memory episode grouping engine with open/extend/merge/close/timeout/capacity logic, deterministic correlation key derivation, and template-based summary generation.
- **Deliverables**:
  - `core/episodes/engine.py`, `core/episodes/summary.py`.
  - `core/configuration.py` (`EpisodeConfig` additive).
  - Tests: `test_episode_engine.py`, `test_episode_merge.py`, `test_episode_summary.py`.

### P3.7 — Episode Persistence, Event and Detection Linkage, Restart Recovery `[COMPLETED]`
- **Scope**: Persistence of episode transitions (opened, extended, merged, closed) in single atomic transactions with actor records and event/detection linkage; startup restart recovery force-closing orphaned open episodes as degraded.
- **Deliverables**:
  - `core/storage/repositories/episodes.py`, `core/episodes/recovery.py`.
  - Tests: `test_repo_episodes.py`, `test_episode_recovery.py`.

### P3.8 — Internal Timeline Query API: Keyset Pagination & Coverage Resolution `[COMPLETED]`
- **Scope**: Query engine over stored events/detections/episodes with total ordering, keyset pagination, and three-valued coverage resolution.
- **Deliverables**:
  - `core/timeline/contracts.py`, `core/timeline/cursors.py`, `core/timeline/similarity.py`, `core/timeline/queries.py`.
  - Tests: `test_timeline_query.py`.

### P3.9 — Deterministic Replay Harness Over Stored Evidence `[COMPLETED]`
- **Scope**: Replay execution over persisted observation history asserting bit-for-bit event, detection, and episode reproduction with schema drift handling and read-only isolation.
- **Deliverables**:
  - `core/timeline/replay_contracts.py`, `core/timeline/replay.py`.
  - Tests: `test_replay.py`, `test_replay_schema_drift.py`.

### P3.10 — Self-Monitoring & Recursion Guard `[COMPLETED]`
- **Scope**: Cortex self-metrics measurement against ADR-012 budget without generating events about itself, full-identity recursion guard, and psutil isolation.
- **Deliverables**:
  - `core/adapters/self_metrics.py`, `core/selfmon/contracts.py`, `core/selfmon/recursion_guard.py`, `core/selfmon/collector.py`.
  - Additive extensions in `core/adapters/__init__.py` and `core/events/pipeline.py`.
  - Tests: `test_self_metrics_adapter.py`, `test_recursion_guard.py`, `test_selfmon_collector.py`, `test_pipeline_recursion_guard.py`.

### P3.11 — Wiring, Operator CLI, Golden Scenarios, Crash Recovery, Docs & Exit Gate `[COMPLETED]`
- **Scope**: Bootstrap wiring, CLI subcommands (`cortex timeline`, `cortex episodes`, `cortex episode`, `cortex similar`, `cortex recurrence`, `cortex replay`, `cortex db`, `cortex self`), 8 golden scenarios (T1–T8), crash recovery tests, updated docs, and Phase 3 exit gate.
- **Deliverables**:
  - `core/bootstrap.py`, `cli.py`.
  - `tests/golden/phase3/**`, `tests/test_golden_phase3.py`, `tests/test_cli_phase3.py`, `tests/test_crash_recovery.py`.
  - `docs/USER_GUIDE.md`, `docs/ARCHITECTURE.md`.




---

## Phase 4 — Product Surface (v0.4.0 — The Mockup Becomes Real)

### P4.0 — Phase 3 Exit-Gate Verification, Surface Inventory & Scaffolding `[COMPLETED]`
- **Scope**: Verify Phase 3 exit gate, document public API surface in `docs/PHASE3_SURFACE.md`, write ADR-020 through ADR-025, register pytest markers, add configuration sections (`[api]`, `[tui]`, `[explanation]`, `[export]`), and scaffold empty packages (`presentation`, `api`, `client`, `tui`).
- **Deliverables**:
  - `presentation/__init__.py`, `api/__init__.py`, `client/__init__.py`, `tui/__init__.py`.
  - `docs/PHASE3_SURFACE.md`, `docs/adr/ADR-020` to `ADR-025`.
  - `tests/test_phase3_surface_doc.py`, `tests/test_phase4_scaffolding.py`.
  - Extensions in `pyproject.toml` and `core/configuration.py`.

### P4.1 — Presentation Contracts & The Template Catalogue `[COMPLETED]`
- **Scope**: Epistemic contracts (`EpistemicLevel`, `MissingReason`, `EvidenceChip`, `Claim`, `Explanation`, `PanelState`), versioned template catalogue (`TemplateId`, `render_template`), `format_quantity()`, `sanitize_display()`, and AST string construction linter.
- **Deliverables**:
  - `presentation/contracts.py`, `presentation/templates.py`, `presentation/formatting.py`, `presentation/sanitize.py`.
  - Tests: `test_presentation_contracts.py`, `test_templates.py`, `test_sanitize.py`, `test_language_discipline_phase4.py`.

### P4.2 — The Deterministic Explanation Engine (`NullReasoner`) — Core `[COMPLETED]`
- **Scope**: Pure functional assessment engine generating ordered facts, integer-scored temporal correlations, lookback recurrence, and missing evidence with explicit `INSUFFICIENT_EVIDENCE` fallback.
- **Deliverables**:
  - `presentation/explanation/scope.py`, `facts.py`, `correlation.py`, `recurrence.py`, `missing.py`, `engine.py`.
  - Tests: `test_explanation_scope.py`, `test_explanation_facts.py`, `test_explanation_correlation.py`, `test_explanation_recurrence.py`, `test_explanation_engine.py`.

### P4.3 — Epistemic Policy Engine, Rubric & Degradation `[COMPLETED]`
- **Scope**: Epistemic level derivation with hard caps, confidence rubric scoring (0..15), downgrade-only rule, and unreachable `CONCLUDED`.
- **Deliverables**:
  - `presentation/epistemics.py`.
  - Tests: `test_epistemics.py`.

### P4.4 — Explanation Golden Fixtures & Scenario U1 (The Constitution Test) `[COMPLETED]`
- **Scope**: Deterministic test fixtures (U1–U4, U7) under `tests/golden/phase4/`, asserting `INSUFFICIENT_EVIDENCE` for unattributed CPU spikes (naming no cause/actor), epistemic badges, and byte-frozen output.
- **Deliverables**:
  - `tests/golden/phase4/**`, `tests/test_golden_explanations.py`, `tests/fixtures/db_builder.py`.

### P4.5 — CLI Read Commands (`capabilities`, `observers`, `timeline`, `episode`, `self`) `[NEXT]`
- **Scope**: CLI read commands with `--json` / `--plain` formats, pagination, exit codes, retention coverage banners, and non-blocking store access.
- **Deliverables**:
  - `cli.py` additive updates.
  - Tests: `test_cli_reads.py`.


### P4.6 — Deterministic & Redacted Export Bundle
- **Scope**: Single-file JSON and zip multi-format export bundles with formula injection escaping and SHA-256 checksum manifest.
- **Deliverables**:
  - `presentation/export/bundle.py`, `csv_export.py`, `sanitizer.py`.
  - Tests: `test_export_bundle.py`, `test_csv_sanitizer.py`.

### P4.7 — Loopback Read-Only HTTP API
- **Scope**: Standard library `ThreadingHTTPServer`, 13 endpoints, local token auth, bounded queries, and `problem+json` error responses.
- **Deliverables**:
  - `api/server.py`, `api/routes/**`, `api/auth.py`, `api/errors.py`.
  - Tests: `test_api_server.py`, `test_api_routes.py`, `test_api_auth.py`.

### P4.8 — Stdlib HTTP Client Package & Fake Transport
- **Scope**: Standard library `urllib.request` client and `FakeTransport` for testing without open sockets.
- **Deliverables**:
  - `client/http_client.py`, `client/fake_transport.py`, `client/errors.py`.
  - Tests: `test_http_client.py`.

### P4.9 — TUI Architecture, Layout, CSS & Navigation
- **Scope**: Textual app, grid layout, header/footer, status bar, screen navigation, and theme tokens.
- **Deliverables**:
  - `tui/app.py`, `tui/layout.py`, `tui/styles.tcss`, `tui/screens/**`.
  - Tests: `test_tui_layout.py`, `test_tui_navigation.py`.

### P4.10 — TUI Live Panels, Command Palette & Evidence Drilldown
- **Scope**: Live panel widgets, command palette with fixed grammar, and evidence inspection modal.
- **Deliverables**:
  - `tui/widgets/**`, `tui/palette.py`, `tui/inspect_modal.py`.
  - Tests: `test_tui_widgets.py`, `test_command_palette.py`, `test_inspect_drilldown.py`.

### P4.11 — Untrusted-String Defence, Golden Scenarios (U1–U10) & Degradation Matrix
- **Scope**: Hostile string rendering tests, degradation matrix, and 10 end-to-end product golden scenarios.
- **Deliverables**:
  - `tests/test_untrusted_rendering.py`, `tests/test_degradation_matrix.py`, `tests/golden/phase4/**`, `tests/test_golden_phase4.py`.

### P4.12 — ADR-012 Resource Benchmark, Docs & Phase 4 Exit Gate
- **Scope**: 60-second self-metrics resource benchmark (<45MB / <120MB RSS), comprehensive user guide and architecture updates, and final Phase 4 quality gate.
- **Deliverables**:
  - `tests/bench_resources.py`, `docs/USER_GUIDE.md`, `docs/ARCHITECTURE.md`, `docs/BENCHMARK_RESULTS.md`.

---

## Out of Scope for Phase 4
- Any AI, LLM, model provider, or reasoning engine (P4.1 NullReasoner only).
- Natural language query parsing / free-form NLP.
- Mutating endpoints / system actions / process termination.
- ETW or native OS kernel drivers.
- Remote / non-loopback access without explicit 3-factor opt-in.

