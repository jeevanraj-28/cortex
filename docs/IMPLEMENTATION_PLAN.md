# Cortex Implementation Plan — Phase 5: Reasoning, Recommendations & Controlled Actions (`v1.0.0`)

## Phase Overview & Directives
Phase 5 implements grounded reasoning, closed recommendation generation, and controlled non-mutating actions on top of the Phase 1–4 foundations.

### Core Invariants:
1. **Never let intelligence outrun evidence**: Model claims citing nonexistent evidence are mechanically dropped.
2. **Zero new runtime dependencies**: stdlib `urllib.request` over loopback; no Pydantic, no OpenAI/Ollama client packages (ADR-026).
3. **Out-of-process model execution**: Cortex does not run in-process weights or tokenizers.
4. **Non-mutating actions in Phase 5**: Only `notify.v1` and `diagnostic_collect.v1` are implemented; mutating action types have zero registered handlers (ADR-032).
5. **Causal-Upgrade Gate**: `CONCLUDED` is reachable only when all 5 deterministic preconditions are satisfied (ADR-029).

---

## Phase 5 Task Sequence

### P5.0 — Phase 4 Exit-Gate Verification, Surface Inventory & Scaffolding `[COMPLETED]`
- **Scope**: Full Phase 4 exit gate proof, `docs/PHASE4_SURFACE.md` inventory, package skeletons with `TRUST:` headers, `pyproject.toml` markers, configuration sections, 8 ADRs (ADR-026 to ADR-033), and scaffolding tests.
- **Deliverables**:
  - `docs/PHASE4_SURFACE.md`
  - `docs/adr/ADR-026*.md` through `docs/adr/ADR-033*.md`
  - `src/cortex_v1/reasoning/`, `src/cortex_v1/recommendations/`, `src/cortex_v1/actions/`
  - `tests/test_phase5_scaffolding.py`

### P5.1 — Evidence Package Contracts and Deterministic Bounded Builder `[COMPLETED]`
- **Scope**: `EvidenceKind`, `EvidenceItem`, `EvidenceGap`, `EvidenceIndexEntry`, `EvidencePackage`, `PackageQuality`, and `build_evidence_package(...)`. Ordinal ID assignment (`ev-0001`), budget enforcement, and gap retention.
- **Deliverables**: `reasoning/contracts.py`, `reasoning/evidence.py`, `tests/test_evidence_package.py`.

### P5.2 — Evidence Package Golden Fixtures and Bounding Accounting `[COMPLETED]`
- **Scope**: Six golden bundles (rich, sparse, capability-gapped, retention-gapped, adversarial, oversized) and evidence factories.
- **Deliverables**: `tests/fixtures/evidence/*.json`, `tests/test_evidence_goldens.py`, `tests/factories/evidence_factories.py`.

### P5.3 — Reasoning Contracts, Provider Protocol, and `NullReasoner` `[COMPLETED]`
- **Scope**: `QuestionKind`, `ReasoningRequest`, `ReasoningResponse`, `ModelStatus`, `ReasoningProvider` protocol, and `NullReasoner` implementation wrapping Phase 4 explanation engine.
- **Deliverables**: `reasoning/contracts.py`, `reasoning/providers/null.py`, `tests/test_reasoning_contracts.py`, `tests/test_null_reasoner.py`.

### P5.4 — Response Schema, Strict Parser, and the One-Retry Loop `[COMPLETED]`
- **Scope**: `RESPONSE_JSON_SCHEMA`, `parse_response(...)` with depth, length, and enum checks, and single-attempt retry feedback loop.
- **Deliverables**: `reasoning/schema.py`, `reasoning/parser.py`, `tests/test_response_parser.py`.

### P5.5 — `ClaimValidator`: Grounding, Unknown-ID Deletion, and the Causal-Upgrade Gate `[COMPLETED]`
- **Scope**: Grounding pipeline dropping unreferenced claims, language linting, and the 5-precondition Causal-Upgrade Gate for `CONCLUDED`.
- **Deliverables**: `reasoning/claims.py`, `tests/test_claim_validator.py`.

### P5.6 — Prompt Assembly and Injection Defence `[COMPLETED]`
- **Scope**: `SYSTEM_INSTRUCTION`, `fence_delimiter(package)`, prompt rendering, and the 14-item red-team corpus.
- **Deliverables**: `reasoning/prompt.py`, `tests/test_prompt_assembly.py`, `tests/redteam/test_prompt_injection.py`, `tests/fixtures/redteam/corpus.json`.

### P5.7 — `OllamaProvider` on stdlib `urllib` `[COMPLETED]`
- **Scope**: Standard library HTTP client for local Ollama on loopback, monotonic deadlines, 256 KiB read cap, `probe()` status mapping, and `RecordedProvider`.
- **Deliverables**: `reasoning/providers/ollama.py`, `reasoning/providers/recorded.py`, `tests/test_ollama_provider.py`.

### P5.8 — Reasoning Worker and Persistence `[COMPLETED]`
- **Scope**: Single-flight reasoning worker thread, bounded queue, monotonic timeouts, `RecursionGuard` integration, migration `0003_reasoning.sql`, and `ReasoningRepository`.
- **Deliverables**: `reasoning/worker.py`, `core/storage/migrations/0003_reasoning.sql`, `core/storage/repositories/reasoning_repository.py`, `tests/test_reasoning_worker.py`.

### P5.9 — Reasoning API and CLI `[COMPLETED]`
- **Scope**: `POST /v1/reason`, `GET /v1/reason/{id}`, `GET /v1/model/status`, CLI `cortex reason` and `cortex model status`.
- **Deliverables**: `api/reason_handlers.py`, `client/api_client.py`, `cli_commands/reason.py`, `cli_commands/model.py`, `tests/test_api_reason.py`, `tests/test_cli_reason.py`.

### P5.10 — Red-Team Suite and Reasoning Golden Scenarios `[COMPLETED]`
- **Scope**: Full 14-entry red-team suite and 12 golden reasoning scenarios against `RecordedProvider`.
- **Deliverables**: `tests/redteam/test_injection_end_to_end.py`, `tests/redteam/test_hallucinated_evidence.py`, `tests/test_reasoning_scenarios.py`.

### P5.11 — Recommendation Catalogue, Predicates, and Generator `[COMPLETED]`
- **Scope**: Closed recommendation catalogue, deterministic predicates, and model-free `generate_recommendations(...)`.
- **Deliverables**: `recommendations/contracts.py`, `recommendations/catalogue.py`, `recommendations/predicates.py`, `recommendations/generator.py`, `tests/test_recommendation_catalogue.py`, `tests/test_recommendation_generator.py`.

### P5.12 — Recommendation Persistence, API, CLI and TUI `[COMPLETED]`
- **Scope**: Migration `0004_recommendations.sql`, `RecommendationRepository`, API endpoints, CLI `cortex recommendations`, and TUI recommendations panel.
- **Deliverables**: `core/storage/migrations/0004_recommendations.sql`, `core/storage/repositories/recommendation_repository.py`, `api/recommendation_handlers.py`, `cli_commands/recommendations.py`, `tui/panels/recommendations.py`.

### P5.13 — Action Contracts, Allowlisted Registry, and Default-Deny Policy Engine `[COMPLETED]`
- **Scope**: `ActionProposal`, `evaluate_policy(...)`, `ActionRegistry` with `notify.v1` and `diagnostic_collect.v1` only.
- **Deliverables**: `actions/contracts.py`, `actions/registry.py`, `actions/policy.py`, `actions/handlers/notify.py`, `actions/handlers/diagnostic_collect.py`, `tests/test_action_policy.py`, `tests/test_action_registry.py`.


### P5.14 — Approval Lifecycle, Execution, and Hash-Chained Audit `[COMPLETED]`
- **Scope**: `proposal_fingerprint()`, `issue_approval()`, 5-check pre-execution revalidation, migration `0005_actions.sql`, and tamper-evident hash chain `action_audit`.
- **Deliverables**: `actions/approval.py`, `actions/executor.py`, `actions/audit.py`, `core/storage/migrations/0005_actions.sql`, `core/storage/repositories/action_repository.py`, `tests/test_action_approval.py`, `tests/test_action_audit.py`, `tests/test_repo_actions.py`.

### P5.15 — Action Surfaces and Architecture Proof `[COMPLETED]`
- **Scope**: Action API and CLI, local confirmation enforcement, and AST architecture boundary tests proving no code path exists from model text to system modifications.
- **Deliverables**: `api/action_handlers.py`, `cli_commands/actions.py`, `tui/panels/actions.py`, `tests/test_api_actions.py`, `tests/test_cli_actions.py`, `tests/test_tui_actions.py`, `tests/test_architecture_boundaries.py`.

### P5.16 — Scenarios A–J, Soak, Benchmarks, Documentation, Exit Gate, `v1.0.0` `[COMPLETED]`
- **Scope**: Master prompt scenarios A–J, 12-hour soak test, resource benchmarks, comprehensive security documentation (`docs/SECURITY.md`), final Phase 5 exit gate, and `v1.0.0` tag.
- **Deliverables**: `tests/test_master_scenarios.py`, `tests/test_soak_benchmarks.py`, `docs/REASONING.md`, `docs/ACTIONS.md`, `docs/SECURITY.md`, `CHANGELOG.md`.

---

## 🎯 Phase 5 Complete — Cortex `v1.0.0` Released
All 17 Phase 5 milestones (P5.0 through P5.16) are fully implemented, statically typed, and verified by 1,007 automated tests across unit, integration, storage, reasoning, action safety, and architecture boundary test suites.


