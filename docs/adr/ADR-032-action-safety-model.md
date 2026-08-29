# ADR-032: Action Safety Model: Default Deny, Non-Mutating Handlers, and Hash-Chained Audit

## Status
Accepted

## Context
Automated action execution on a host system presents substantial risks of system instability, data loss, and unauthorized elevation. A rigorous safety boundary is required before any action execution mechanism is introduced.

## Decision
1. **Default-Deny Policy Engine**: All actions are disabled by default (`actions.enabled = false`). Every proposal must satisfy risk tier, actor allowlist, cooldown, rate limit, and live-state validation.
2. **Non-Mutating Handlers Only in Phase 5**: Phase 5 registers exactly two handlers: `notify.v1` and `diagnostic_collect.v1`. Mutating action types (`process.terminate`, `service.restart`, `config.write`, `file.delete`) exist only as enum members with **no registered handlers**.
3. **Payload-Bound Single-Use Approvals**: Approvals are cryptographic tokens bound to the proposal fingerprint, valid for 300s, and consumed atomically upon execution.
4. **Pre-Execution Revalidation**: Immediately before dispatching an action, live system state is re-evaluated to ensure the target identity has not changed (e.g. process recycled).
5. **Tamper-Evident Hash Chain Audit**: Every proposal, approval, decision, and execution is appended to an append-only audit log where each row includes `prev_hash` and `entry_hash`.

## Rejected Alternatives
1. **Unattended / Automatic Action Execution**:
   - Rejected: Human approval is mandatory for all action executions.
2. **Implementing Process Termination in Phase 5**:
   - Rejected: Mutating handlers require dedicated OS-specific containment and will be tackled in subsequent phases.

## Consequences
- **Positive**: Complete safety boundary; zero possibility of unauthorized or unintended system mutations.
- **Negative**: Actions cannot perform automated remediation in Phase 5.
