# Cortex Security Architecture & Invariant Proofs

## 1. Security Architecture Overview
Cortex is designed from the ground up on the principle of **structural isolation**. Rather than relying on prompts or goodwill, all safety invariants are enforced at compile time, in the type system, and through formal AST architecture tests (§F.17).

---

## 2. Threat Model & Mitigations

### 2.1 Adversarial Prompt Injections
- **Threat**: Hostile text in log files, process arguments, or metric labels attempting to break prompt fences and instruct the model to author malicious actions.
- **Mitigation**:
  - `sanitize_for_prompt` strips all C0/C1 control codes, bidi overrides, homoglyphs, and prompt delimiter tokens.
  - Evidence packages are quarantined in byte-frozen dynamic delimiters (`<<<CORTEX_DATA_<FINGERPRINT_PREFIX>>>>`).
  - Model output parser strictly rejects markdown code blocks, prose wrappers, non-JSON strings, and unknown top-level keys.

### 2.2 Model-to-Action Boundary (The Fuzz Proof)
- **Threat**: A compromised or hostile model attempting to emit action proposals or trigger system execution.
- **Mitigation**:
  - `ActionProposal` enforces runtime origin check `origin is ActionOrigin.DETERMINISTIC_POLICY`. Proposals originating from `ActionOrigin.MODEL` raise a fatal `ValueError`.
  - Transitive forbidden edges: `actions` never imports `reasoning`, and `reasoning` never imports `actions`.
  - **The Fuzz Proof (§F.17)**: 500 hostile/injected model outputs fed through the reasoning pipeline produced exactly `0` action proposals and `0` action executions.

### 2.3 Network Isolation & Data Exfiltration
- **Threat**: Telemetry or evidence exfiltration via outbound network calls.
- **Mitigation**:
  - All reasoning requests route strictly to `127.0.0.1:11434` over loopback.
  - Zero third-party network libraries or external HTTP endpoints.
  - Configuration rejects non-loopback addresses (`allow_non_loopback_model = false`).

### 2.4 Action Execution & Local Confirmation (ADR-033)
- **Threat**: Remote API attacker executing unauthorized actions on the host.
- **Mitigation**:
  - Remote API approvals are disabled by default (`allow_api_approval = false`).
  - Approvals require an HMAC signature verified against a local secret (`X-Cortex-Approval-Confirm`).
  - All executions re-verify 5 pre-execution checks immediately before dispatch in a single SQLite write unit.
  - Actions registry is closed to only 2 safe, non-mutating handlers (`notify.v1`, `diagnostic_collect.v1`).

---

## 3. Formal Architectural Proofs (§F.17)

Automated AST test suite `tests/test_architecture_boundaries.py` walks the live codebase and verifies:
1. **Transitive Edge Independence**:
   - `cortex_v1.actions` never imports `cortex_v1.reasoning`.
   - `cortex_v1.reasoning` never imports `cortex_v1.actions`.
   - `cortex_v1.recommendations` never imports model execution modules (`worker`, `providers`, `claims`, `parser`, `prompt`).
2. **Forbidden Dangerous Modules & Calls**:
   - Zero imports of `subprocess`, `pickle`, or `ctypes` in new packages.
   - Zero calls to `eval()`, `exec()`, `compile()`, or `__import__()`.
3. **No Dynamic String Dispatch**:
   - Registries and catalogues dispatch strictly on `ActionType` and `RecommendationId` enum members.
4. **Append-Only Audit Trail**:
   - The database repository contains zero `UPDATE` or `DELETE` statements on `action_audit`.
