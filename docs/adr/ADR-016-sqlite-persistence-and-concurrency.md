# ADR-016: SQLite Persistence and Concurrency Model

- **Status**: Accepted
- **Date**: 2026-08-23
- **Context**: Cortex Phase 3 introduces durable storage for capability records, raw/rolled-up observations, promoted events, detections, episodes, and health telemetry.

---

## 1. Decision

1. **Storage Technology**: Standard library `sqlite3` only. Zero third-party dependencies (`no aiosqlite`, `no alembic`, `no ORM`).
2. **Concurrency Architecture**:
   - Exactly **one writer thread** managing an explicit bounded queue of write requests.
   - A bounded pool of **read-only connections** for queries, each thread-bound.
   - `check_same_thread=True` left at its default; no connection is ever shared across threads.
   - Zero SQLite database operations are permitted on the asyncio event loop thread.
3. **WAL Mode & Pragmas**:
   - `PRAGMA journal_mode = WAL;`
   - `PRAGMA synchronous = NORMAL;`
   - `PRAGMA busy_timeout = 5000;`
   - `PRAGMA foreign_keys = ON;`
   - `PRAGMA auto_vacuum = NONE;`
   - `PRAGMA temp_store = MEMORY;`
4. **Local Database Paths**: Database files must reside on local, fixed storage (reject UNC paths and network file shares at startup to prevent WAL lock corruption). Note: even read-only (`mode=ro`) SQLite connections to a WAL database require a writable `-shm` index file.

---

## 2. Alternatives Considered and Rejected

1. **`aiosqlite` / async SQLite wrapper**: Rejected to avoid external dependencies and obscure SQLite threading semantics. Single writer thread with queues provides superior determinism and isolation.
2. **ORM (SQLAlchemy / Peewee)**: Rejected because ORMs hide exact SQL execution, introduce complex state lifecycles, and risk non-deterministic query compilation.
3. **Connection-per-operation**: Rejected due to high lock acquisition churn and overhead.
4. **Shared connection with `check_same_thread=False`**: Rejected due to catastrophic data races and undefined SQLite behaviors under concurrency.
5. **Flat JSON files**: Rejected due to lack of ACID transactions, risk of partial write corruptions, and poor query performance.
