# ADR-020: Loopback Local API Transport via Standard Library ThreadingHTTPServer

## Status
Accepted

## Context
Phase 4 requires exposing a local read-only HTTP API to allow the Terminal User Interface (TUI) and local CLI tools to inspect observations, events, detections, episodes, timeline ranges, and system health.
The original 5-phase architectural plan suggested using FastAPI with Uvicorn. However, Phase 4 operates under strict memory and resource budget constraints (ADR-012), capping the idle daemon at `< 45 MB RSS`.

## Decision
We reject FastAPI, Starlette, Pydantic v2, and Uvicorn.
We implement the local loopback HTTP API using Python's standard library `http.server.ThreadingHTTPServer`.

### Technical Parameters:
1. **Binding**: Default strictly to `127.0.0.1`. Non-loopback binding is forbidden unless three independent explicit opt-ins are provided in configuration and environment.
2. **Concurrency**: `ThreadPoolExecutor` with `max_workers = 4`.
3. **Database Isolation**: Handlers never open ad-hoc SQLite connections; each thread acquires a connection from the read-only pool (`ReadOnlyConnectionPool` with `PRAGMA query_only = ON`).
4. **Authentication**: Local bearer token stored in a protected local file (`var/api_token`, file permissions `0o600` on POSIX, ACL on Windows).
5. **Errors**: Structured `application/problem+json` envelopes adhering to RFC 7807.

## Rejected Alternatives & Reasons for Rejection
1. **FastAPI + Uvicorn + Pydantic v2**:
   - *Memory Overhead*: The import graph of FastAPI, Starlette, Pydantic, AnyIO, and Uvicorn adds 30–50 MB of baseline RSS on Python 3.11 before handling a single request. This alone would immediately breach the ADR-012 budget (<45 MB).
   - *Surface Mismatch*: Phase 4's API is read-only, loopback-only, single-client, and consists of 13 hand-written verbatim JSON endpoints. Dynamic OpenAPI generation and runtime type coercion provide zero value over fixed dataclass serializers.
   - *Determinism*: External framework middleware can reorder headers or modify error JSON shapes across version updates.
2. **AIOHTTP / Tornado / Quart**:
   - Rejected due to third-party dependency footprint and memory overhead.

## Consequences
- **Positive**: Zero new dependencies added to the daemon core; daemon idle RSS remains ~33 MB (well below the 45 MB budget); byte-identical canonical JSON responses are easily guaranteed.
- **Negative**: Route dispatching, query string parsing, and header parsing must be implemented using standard library utilities.
