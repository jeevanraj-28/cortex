# Cortex Phase 4 Degradation Matrix Reference (§F.13.4)

This document specifies the exact, honest behaviors across all three product surfaces (**CLI**, **HTTP API**, and **Textual TUI**) for every possible failure, partial, or degraded operational state.

---

## 1. The Degradation Matrix

| Condition | CLI Behavior | HTTP API Behavior | Textual TUI Behavior |
|---|---|---|---|
| **1. Daemon Down** | Exits code `3`, prints `E_DAEMON_UNREACHABLE`. | Connection refused / server not listening. | HeaderBar renders `daemon: DOWN`, BasePanels display `ERROR: E_DAEMON_UNREACHABLE`. |
| **2. API Refused to Bind** | Direct SQLite commands still operate against local storage. | Port refused / not bound. | `cortex tui` launcher exits code `3` `E_DAEMON_UNREACHABLE`. |
| **3. Storage Degraded** | Exits code `5` with honesty warning; non-corrupted data still printed. | HTTP 200 with `warnings[]` in response envelope. | HeaderBar renders `store: DEGRADED`, affected panels display degradation annotation. |
| **4. Capability Unavailable** | Field displays explicit `MissingReason`. | Quantity contains `missing_reason: "<REASON>"`. | Panel displays `UNAVAILABLE` state with elevation guidance. |
| **5. Range Outside Retention** | Banner displays retention clamp (`Retained window: ...`). | Envelope has `coverage.clamped = true`, `fully_covered = false`. | Panel displays `UNAVAILABLE` state with `NOT_RETAINED` message. |
| **6. Result Truncated** | Displays `+N more` count; exits `6` if `--strict` is set. | Envelope has `coverage.partial = true` and `next_cursor`. | Panel displays `PARTIAL` state with exact `+N more (truncated)` count. |
| **7. Invalid Token** | Exits code `4` with authentication error. | HTTP 401 `invalid_token` with RFC 7807 problem details. | Panel displays `ERROR` state with token remediation instructions. |
| **8. Terminal Too Small** | N/A (Standard line-oriented terminal output). | N/A (JSON over HTTP transport). | Displays high-contrast `TERMINAL_TOO_SMALL` overlay (requires $\ge 100 \times 30$). |

---

## 2. Core Honesty Invariants

1. **EMPTY vs. UNAVAILABLE Distinction (§F.13.3)**:
   - `EMPTY`: A fully covered query window yielded zero matching records.
   - `UNAVAILABLE`: Records could not be retrieved due to retention pruning (`NOT_RETAINED`) or unprobed capabilities (`REQUIRES_ELEVATION`).
   - `EMPTY` never displays a bare `0` measurement; `UNAVAILABLE` never displays `0`, `--`, or blank.

2. **No Data Fabrication**:
   - Under storage degradation or daemon disconnections, Cortex never fabricates placeholder data. Stale data is explicitly tagged `STALE (N s ago)` and replaced by `ERROR` after 3 consecutive refresh failures.

3. **Scenario U1 & U10 Compliance**:
   - When evidence is inadequate, Cortex renders `INSUFFICIENT EVIDENCE`, attributes **no** actor, and names zero causes.
   - Cortex never renders causal conclusions (`CONCLUDED` is strictly unreachable).
