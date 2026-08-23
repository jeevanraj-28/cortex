# Cortex Phase 1 — Implementation Plan

This document defines the roadmap and atomic milestones for Cortex Phase 1 (Foundation & Observers).

---

## Atomic Tasks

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
  - `core/adapters/errors.py`: Exception taxonomy (`CapabilityUnavailableError`, `MeasurementFailedError`, `MeasurementTimeoutError`).
  - `core/observers/base.py`: Isolation via `asyncio.to_thread`, sequence tracking, status derivation.
  - `core/observers/`: `CpuObserver`, `MemoryObserver`, `ProcessObserver`, `NetworkObserver`, `DiskObserver`.
  - `core/adapters/`: `PsutilSystemAdapter`, `MockSystemAdapter`.
  - `tests/test_lint_observers.py`: AST lint enforcing that no observer module imports or references `psutil`.
  - `tests/test_adapters_psutil.py`: Real-system integration tests under `@pytest.mark.integration`.

### P1.6 — DI Wiring, Operator CLI & Continuity `[COMPLETED]`
- **Scope**: Complete DI bootstrap in `create_app()`, operator CLI surface, failure isolation, and live validation.
- **Deliverables**:
  - `core/bootstrap.py`: Full DI registration of observers, scheduler, probe, adapter, and clock.
  - `cli.py`: `cortex doctor` and `cortex status` with human and `--json` outputs.
  - `tests/test_failure_isolation.py`: Isolation validation when an observer fails repeatedly.
  - `tests/test_fabrication_guards.py`: Validation across all 5 domains when adapter is unavailable.
  - `docs/`: `IMPLEMENTATION_PLAN.md`, `IMPLEMENTATION_STATUS.md`, `AGENT_HANDOFF.md`.

---

## Out of Scope for Phase 1
- Native ETW/Windows-API adapters (deferred to Phase 2+ per ADR-011).
- Process tree graph reconstruction (Phase 1 captures process samples with PPID only).
- Network packet capture or payload inspection (strictly prohibited).
