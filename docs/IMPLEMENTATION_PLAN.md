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

## Out of Scope for Phase 2
- SQLite persistence, episodes, timeline query API.
- Self-monitoring recursion guard, TUI, HTTP API.
- Any AI/LLM/reasoning, recommendations, actions.
- ETW/native adapters, process-tree reconstruction, GPU.
- Packet payload capture (permanently forbidden).
