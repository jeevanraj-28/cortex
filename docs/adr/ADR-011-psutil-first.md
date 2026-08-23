# ADR-011 — psutil-first, ETW-optional

**Status:** Accepted
**Date:** 2026-08-22
**Deciders:** Project Lead
**Depends on:** ADR-001 (Cortex is an Observer), ADR-010 (Observer Polling Clarification)

## Context

Phase 1 needs five observers (CPU, memory, process, network, disk) that collect
real metrics on Windows. Three mechanism options were evaluated:

1. Native Windows APIs via ctypes / `win32api` (GetSystemTimes, GlobalMemoryStatusEx, etc.)
2. `psutil` — cross-platform, maintained, wraps the native calls, pip-installable
3. ETW (Event Tracing for Windows) via `pywintrace` or native helper — event-driven, requires Administrator

ADR-001 and Decision #001 favour event-driven collection. ADR-010 authorises
polling for Phase 1 with per-observer justification and a documented migration
path.

## Decision

**The primary collection mechanism for all five Phase 1 observers is
`psutil`** (adaptive polling). ETW is not implemented in Phase 1.

The adapter is named for its *mechanism* — `PsutilSystemAdapter` — not its OS,
because this ADR makes mechanism the negotiated axis. A future real
Windows-API/ETW adapter would be a *separate* class (e.g.
`WindowsEtwSystemAdapter`), not a redefinition of this one.

Every `ObservationResult` records its `mechanism` field (e.g.
`"psutil.cpu_percent"`, `"psutil.virtual_memory"`) so that downstream consumers
know exactly how a value was obtained. The `mechanism` field is designed to
accept ETW provider names when they arrive.

## Consequences

- `psutil` is added as a runtime dependency (pinned in `pyproject.toml`).
- The old `WindowsSystemAdapter` (which returned zeros and empty lists) is
  replaced by `PsutilSystemAdapter`. No backwards-compatibility alias is kept —
  this is a pre-1.0 private codebase with no external consumers.
- All platform-specific code lives behind the `SystemAdapter` abstraction, so a
  native sidecar or ETW adapter can be dropped in later without touching domain
  logic.
- Administrator/elevation is **not required** for Phase 1.
- No `pywintrace`, no native helper, no ETW providers.

## Alternatives Rejected

- **Native-only (ctypes):** Higher maintenance, duplicates what psutil already
  wraps, no cross-platform test story.
- **ETW in Phase 1:** Requires Administrator, `pywintrace` is not maintained
  at the needed level, and ADR-010 already authorises polling with justification.
  ETW is deferred to a future phase with its own ADR.

## How to Revisit

When a viable, maintained ETW library exists and Phase 2+ detection engines
benefit from event-driven rather than polled data, create a new ADR proposing
`WindowsEtwSystemAdapter` as a parallel adapter behind the same
`SystemAdapter` protocol. The `mechanism` field in results will distinguish
the two paths without any change to consumers.
