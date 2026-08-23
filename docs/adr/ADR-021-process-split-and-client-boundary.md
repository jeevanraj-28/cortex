# ADR-021: Process Split and Client Boundary

## Status
Accepted

## Context
The Terminal User Interface (TUI) provides rich visual dashboards, interactive modals, and data drilldowns. Textual and terminal rendering engines require dynamic memory allocations for layout trees, style caches, and virtual DOM widgets, which could impact the daemon's runtime budget and stability.

## Decision
1. **Process Isolation**: The TUI runs as an independent client process (`cortex tui`) separate from the daemon process (`cortexd`). The TUI has its own budget (< 120 MB RSS, < 2.0% CPU) and cannot bloat or crash the daemon.
2. **Client Boundary**: The TUI communicates with the daemon exclusively via the loopback HTTP API using a standard library HTTP client based on `urllib.request`.
3. **AST Lint Enforcement**: AST linters strictly enforce that `cortex_v1.tui` and `cortex_v1.client` never import `sqlite3`, `cortex_v1.core.storage`, `cortex_v1.core.observers`, `cortex_v1.core.adapters`, or `psutil`.
4. **Optional Dependency**: Textual is declared as an optional extra `[project.optional-dependencies] tui = ["textual>=0.60,<1.0"]`. Core CLI commands run without Textual installed. If `cortex tui` is invoked without Textual, it exits cleanly with exit code 7 and a registered template message (`E_TUI_EXTRA_MISSING`), never raising an uncaught `ImportError` traceback.

## Rejected Alternatives & Reasons for Rejection
1. **In-Process TUI in Daemon**:
   - Rejected because terminal resizing, widget re-renders, and UI event loops would pollute the daemon's tight memory footprint (<45 MB RSS) and violate the single-writer/thread safety model.
2. **Direct SQLite Access from TUI**:
   - Rejected because concurrent readers across uncoordinated processes can contend on locks, bypass daemon-level rate limiting, and circumvent API token authentication.

## Consequences
- **Positive**: Strict isolation of failure modes; daemon memory remains predictable; TUI can crash or restart without interrupting background collection or detection.
- **Negative**: Communication involves loopback HTTP serialization overhead (bounded to < 5ms for local queries).
