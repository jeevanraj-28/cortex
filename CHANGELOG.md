# Changelog

All notable changes to Cortex are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.0.0] - 2026-08-29

### Phase 5: Reasoning, Recommendations, and Controlled Actions

#### Added
- **Reasoning Engine (`cortex_v1.reasoning`)**:
  - `EvidencePackage` byte-frozen contracts with dynamic SHA-256 fingerprinting and mandatory gap inclusion (§F.2).
  - Dynamic prompt delimiters (`<<<CORTEX_DATA_<FP>>>>`) with full injection defense (`sanitize_for_prompt`) (§F.8).
  - Strict JSON response parser rejecting markdown code fences, prose wrappers, float confidences, and unknown keys with bounded single-retry loop (§F.5).
  - Four-layer claim grounding pipeline verifying evidence index resolution, §H language discipline, and deterministic epistemic capping (§F.6).
  - Causal-upgrade gate enforcing 5 mandatory preconditions before upgrading a hypothesis to `CONCLUDED` (§F.7).
  - In-process loopback provider (`OllamaProvider`) and byte-frozen test provider (`RecordedProvider`) (§F.3, §F.4).
  - Dedicated background reasoning worker with bounded queues, circuit breakers, and crash recovery (§F.11).
  - SQLite storage migration `0004_reasoning.sql` tracking reasoning requests and outcomes (§F.15.1).
- **Recommendation Engine (`cortex_v1.recommendations`)**:
  - Closed 8-entry recommendation catalogue containing only non-mutating `INVESTIGATE` and `SAFE_DIAGNOSTIC` templates (§F.10).
  - Pure deterministic recommendation generator consuming `EvidencePackage` without model involvement by construction (§F.10).
  - SQLite table `recommendations` with secondary indexes and cursor-based deterministic pagination (§F.15.2).
  - Recommendations HTTP API (`/v1/recommendations`, `/v1/recommendations/{id}`) and CLI commands (`cortex recommend`).
- **Controlled Actions (`cortex_v1.actions`)**:
  - Pure default-deny policy engine evaluating explicit 10-step conjunctions (§F.12.1).
  - Allowlisted registry closed to non-mutating handlers: `notify.v1` and `diagnostic_collect.v1` (§F.12.3).
  - Approval lifecycle enforcing payload-bound tokens, expiration TTLs, and ADR-033 local HMAC confirmation (§F.12.1).
  - Strict 5-check pre-execution revalidation before handler dispatch (§F.12.2).
  - SQLite storage migration `0005_actions.sql` and tamper-evident append-only hash chain `action_audit` (§F.12.3, §F.15.3).
  - Action HTTP API endpoints (`/v1/actions/preview`, `/v1/actions/{id}/approve`, `/v1/actions/{id}/execute`, `/v1/actions`, `/v1/actions/{id}`) and CLI commands (`cortex action`).
  - Terminal presentation panels for recommendations and actions with zero storage coupling (§F.14).
- **Architecture Proof Test Suite (`tests/test_architecture_boundaries.py`)**:
  - AST scans proving 0 transitive edges between `actions` and `reasoning`, and 0 model imports in `recommendations` (§F.17).
  - Zero imports of `subprocess`, `pickle`, or `ctypes` and zero calls to `eval`, `exec`, `compile`, or `__import__` (§F.17).
  - The Fuzz Proof proving 500 hostile/injected model outputs produce exactly 0 proposals and 0 executions (§F.17).
- **Master Scenarios & Soak Suite**:
  - End-to-end Master Scenarios A–J (`tests/test_master_scenarios.py`).
  - 12-hour simulated soak test verifying linear storage growth, zero resource leaks, and database integrity (`tests/test_soak_benchmarks.py`).

#### Changed
- Bumped API version to 1.0.0 and verified all Phase 1–4 capabilities remain intact.
- Enforced strict §H language discipline across all model-authored and system-generated outputs.

---

## [0.4.0] - Phase 4 Release
- Observability API and client surfaces.
- Terminal User Interface (TUI).
- Epistemic UI contracts.

## [0.3.0] - Phase 3 Release
- SQLite persistence engine, WAL mode, single-writer multi-reader concurrency.
- Episode correlation and retention pruning.

## [0.2.0] - Phase 2 Release
- Detection engine and heuristic rules.
- Structured timeline and event envelopes.

## [0.1.0] - Phase 1 Release
- Core operating contract, observers, and event bus.
