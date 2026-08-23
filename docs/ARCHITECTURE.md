# Cortex v1.0 Architecture Document

## 1. System Overview

Cortex is architected as a local-first, modular observability and event-driven intelligence layer. The architecture cleanly separates metric collection, event promotion, asynchronous bus routing, evidence-linked detection, behavioral episode grouping, SQLite WAL persistence, timeline queries, and self-monitoring.

```
+-----------------------------------------------------------------------------------+
|                                Cortex Runtime                                     |
+-----------------------------------------------------------------------------------+
                                         |
               +-------------------------+-------------------------+
               |                                                   |
     +-------------------+                               +--------------------+
     |  Phase 1 Observers |                               | Plugin Subsystem   |
     | (CPU/Mem/Proc/Net) |                               | (Sandboxed Specs)  |
     +-------------------+                               +--------------------+
               |
               v
     +-------------------------------------------------------------------------+
     |                      Observation Scheduler                              |
     |           (Global Result Sink: EventPromotionPipeline)                  |
     +-------------------------------------------------------------------------+
                                         |
                                         v
     +-------------------------------------------------------------------------+
     |                      Event Promotion Pipeline                           |
     |  (CpuPromoter, MemPromoter, ProcPromoter, NetPromoter, DiskPromoter)    |
     |  [Recursion Guard: Filters Cortex's own process before publication]     |
     +-------------------------------------------------------------------------+
                                         |
                                         v
     +-------------------------------------------------------------------------+
     |                          Event Bus (Two-Lane)                           |
     |      Critical Lane (FIFO)                Metric Lane (Coalescing)       |
     +-------------------------------------------------------------------------+
               |                                                   |
               +-------------------------+-------------------------+
                                         |
                                         v
     +-------------------------------------------------------------------------+
     |              Detection Engine & Alert-Storm Suppressor                  |
     |   (RapidSpawn, ShortLived, Spike, ConnSurge, Flapping, PressureComb)    |
     +-------------------------------------------------------------------------+
                                         |
                                         v
     +-------------------------------------------------------------------------+
     |                      Episode Correlation Engine                         |
     |  (Deterministic actor grouping, merges, duration splits, quiescence)    |
     +-------------------------------------------------------------------------+
                                         |
                                         v
     +-------------------------------------------------------------------------+
     |                 Persistence Layer & Storage Engine                      |
     |  - StorageEngine (State: HEALTHY / DEGRADED / STOPPED)                  |
     |  - StorageWriter (Single writer thread, bounded work queue, batching)   |
     |  - ReadOnlyConnectionPool (PRAGMA query_only=ON, thread isolation)      |
     |  - SQLite DB (WAL mode, foreign keys, 8 migration steps)                |
     |  - RetentionPruner (Multi-class deterministic pruning R1–R6)            |
     |  - Crash-Recovery (Force-close orphaned open episodes on startup)       |
     +-------------------------------------------------------------------------+
                                         |
               +-------------------------+-------------------------+
               |                                                   |
               v                                                   v
+------------------------------------+             +-------------------------------+
|       Timeline Query Engine        |             |  Stored Evidence Replay Engine|
| (Keyset pagination, actor queries, |             | (Read-only replay, schema     |
|  recurrence, episode similarity,   |             |  drift checks, bit-for-bit    |
|  retention coverage honesty)       |             |  reproducible fingerprints)   |
+------------------------------------+             +-------------------------------+
```

---

## 2. Event Backbone Architecture

### 2.1 Bounded Two-Lane Event Bus
- **Critical Lane**: Dedicated to discrete lifecycle and security telemetry (`process.started`, `process.exited`, `network.connection.opened`, `network.connection.closed`). Uses strict FIFO ordering and backpressure with quarantine isolation.
- **Metric Lane**: Dedicated to periodic metric excursions (`cpu.threshold.crossed`, `memory.pressure.changed`, `disk.activity.changed`). Uses stateful coalescing to prevent queue starvation.

### 2.2 Event Envelope
All events follow a uniform schema:
- `event_id`: Deterministic UUID5 or Sequential ID.
- `lane`: `critical` or `metric`.
- `occurred_at_utc` & `observed_at_utc`: Full UTC microsecond precision timestamps.
- `monotonic_ts`: Nanosecond-accurate time reference.
- `actor` & `resource`: Structured `ActorRef` / `ResourceRef` identifiers.
- `quality`: `EventQuality` carrying observation completeness and status.
- `payload`: Strictly typed, immutable payload frozen dataclass.

---

## 3. Storage & Persistence Architecture (§F.7, §F.8)

### 3.1 Concurrency & Isolation
- **WAL Mode (`journal_mode = WAL`)**: Allows concurrent reads without blocking writes, and writes without blocking reads.
- **Single-Writer Thread**: All mutating operations pass through a dedicated `StorageWriter` thread consuming from an explicit bounded work queue.
- **Read-Only Pool**: Dedicated pool of connections opened with `PRAGMA query_only = ON` for timeline and replay queries.
- **Degraded Fallback**: If disk writes fail, the engine transitions to `DEGRADED`, buffering into a circular spill buffer while keeping the event bus and live detection operational.

### 3.2 Multi-Class Retention Engine
Executes deterministic pruning across 6 data classes:
1. `health_metrics`
2. `episodes`
3. `detections`
4. `events`
5. `observation_payloads`
6. `observations`

Enforces explicit reference integrity guards (R1–R6) to guarantee that no referenced parent record is pruned while a dependent child remains.

---

## 4. Episode Correlation Subsystem (§F.11)

- **Grouping**: Groups related events and detections by actor identity into cohesive `Episode` units.
- **Merges**: Merges episodes sharing primary actor identity deterministically (earlier open time survives).
- **Crash Recovery**: Orphaned open episodes surviving ungraceful process terminations are identified on restart and force-closed with `close_reason = PROCESS_RESTART` and `completeness = DEGRADED`.

---

## 5. Timeline & Replay Engine (§F.12, §F.13)

- **Keyset Pagination**: Stable chronological pagination using compound `(occurred_at_utc, item_id)` cursor tokens.
- **Honest Retention Coverage**: Every query computes the exact retained window and flags partial coverage if the requested range extends beyond retained history.
- **Deterministic Replay**: In-memory and stored database replays re-evaluate evidence through current or legacy detection rules and verify bit-for-bit canonical output fingerprints.

---

## 6. Self-Monitoring & Recursion Guard (§F.14, ADR-012)

- **Recursion Guard**: Evaluates events immediately before publication on the EventBus. Matches against full process identity (`pid:{pid}@{create_time}`), eliminating self-observation feedback loops.
- **Resource Collector**: Periodic non-allocating sampler verifying process CPU and RSS memory against ADR-012 budget (<0.5% CPU, <45MB RSS). Facts are persisted as structured records without alert storms.
