# Cortex Controlled Actions Specification & Security Architecture

## Overview
The Controlled Actions subsystem (§F.12–§F.15, ADR-032, ADR-033) provides safe, deterministic, human-approved diagnostic execution capabilities. Cortex actions are strictly default-deny, non-mutating, approval-gated, and tracked in a tamper-evident hash-chained audit log.

---

## 1. Safety Invariants

1. **Deterministic Default-Deny Policy (§F.12.1)**:
   - `actions.enabled` defaults to `false`.
   - Policy evaluation is a pure function (`evaluate_policy`) evaluating an explicit 10-step conjunction.
   - Any failure denies execution with a typed `PolicyReason`.
2. **Strictly Non-Mutating Registry (§F.12.3)**:
   - The registry is closed to only two allowlisted handlers:
     - `notify.v1` (`NotifyHandler`): Emits structured desktop/terminal notification.
     - `diagnostic_collect.v1` (`DiagnosticCollectHandler`): Captures diagnostic telemetry to a sandboxed output directory (`var/action_output`), with strict path traversal checks.
   - Mutating action types (`process.kill`, `service.restart`, `file.delete`, `config.mutate`) are completely rejected by policy and registry dispatch.
3. **Approval Lifecycle & ADR-033 Local Confirmation**:
   - Approvals are single-use, payload-bound, and expiring (default TTL 300s).
   - Approval tokens are computed over the SHA-256 fingerprint of the canonical proposal JSON.
   - HTTP API approval requires `actions.allow_api_approval = true` AND a valid `X-Cortex-Approval-Confirm` HMAC header (`hmac_sha256(secret, proposal_fingerprint)`). Without it, the API returns `403 approval_requires_local_confirmation`.
4. **Mandatory 5-Check Pre-Execution Revalidation (§F.12.2)**:
   Immediately before execution, `validate_pre_execution` executes five checks in strict order:
   1. `APPROVAL_NOT_FOUND`: Constant-time token match.
   2. `APPROVAL_CONSUMED`: Rejection if `consumed_at_utc` is not NULL.
   3. `APPROVAL_EXPIRED`: Rejection if current time exceeds `expires_at_utc`.
   4. `APPROVAL_FINGERPRINT_MISMATCH`: Constant-time fingerprint verification.
   5. `AUTHORIZATION_VOID`: Live state re-evaluation ensuring runtime target resolution has not changed.
5. **Tamper-Evident Hash Chain Audit Trail (§F.12.3, §F.15.3)**:
   - All proposals, approvals, executions, and policy evaluations are appended to `action_audit`.
   - `calculate_entry_hash` computes SHA-256 over `prev_hash + canonical_json(entry_data)`.
   - The first entry links to `GENESIS_HASH` (`"0" * 64`).
   - `verify_audit_chain` verifies cryptographic continuity and pinpoints the exact sequence number of any tampered entry.
   - The audit log is strictly append-only: zero `UPDATE` or `DELETE` methods exist in the codebase.

---

## 2. Action CLI Commands

```bash
# List recent proposals
cortex action list [--limit 50] [--json]

# Inspect a proposal and verify audit chain
cortex action show <proposal_id> [--json]

# Issue local operator approval
cortex action approve <proposal_id> --confirm

# Execute an approved action
cortex action execute <proposal_id> --token <approval_token>
```

---

## 3. Action API Endpoints

- `POST /v1/actions/preview`: Generates a proposal preview and evaluates policy without execution.
- `POST /v1/actions/{id}/approve`: Issues approval token, enforcing ADR-033 local confirmation bounds.
- `POST /v1/actions/{id}/execute`: Revalidates the 5 pre-execution checks and executes the action.
- `GET /v1/actions`: Lists recent action proposals and execution summaries.
- `GET /v1/actions/{id}`: Returns proposal, execution status, and verified audit trail.
