# Cortex v0.2.0 Architecture Document

## 1. System Overview

Cortex is architected as a local-first, modular observability and event-driven intelligence layer. The architecture cleanly separates metric collection, event promotion, asynchronous bus routing, and evidence-linked detection.

```
+-------------------------------------------------------------------------+
|                           Cortex Runtime                                 |
+-------------------------------------------------------------------------+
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
|       (CpuPromoter, MemPromoter, ProcPromoter, NetPromoter, Disk)       |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
|                          Event Bus (Two-Lane)                           |
|      Critical Lane (FIFO)                Metric Lane (Coalescing)       |
+-------------------------------------------------------------------------+
          |                                                   |
          v                                                   v
+-------------------------------------------------------------------------+
|                  Detection Engine & Event Window                        |
|       (RapidSpawn, ShortLived, Spike, ConnSurge, Flapping, Pressure)    |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
|                      Alert-Storm Suppressor                             |
|       (Duplicate collapsing, cooldown windows, recurrence counts)       |
+-------------------------------------------------------------------------+
                                    |
                                    v
+-------------------------------------------------------------------------+
|                 In-Memory Ring Buffers & Operator CLI                   |
|       (cortex doctor, status, events tail/stats, detect tail/stats)     |
+-------------------------------------------------------------------------+
```

---

## 2. Event Backbone Architecture

### 2.1 Bounded Two-Lane Event Bus
- **Critical Lane**: Dedicated to discrete lifecycle and security telemetry (`process.started`, `process.exited`, `network.connection.opened`). Uses strict FIFO ordering and backpressure with quarantine isolation.
- **Metric Lane**: Dedicated to periodic metric excursions (`cpu.threshold.crossed`, `memory.pressure.changed`). Uses stateful coalescing to prevent queue starvation.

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

## 3. Detection Subsystem Architecture

### 3.1 Sliding Event Window
- Dual eviction bounds: `max_events` count and `max_age_seconds` time horizon.
- Strictly preserves chronological insertion order.

### 3.2 Detection Engine
- Passes incoming events to registered `DetectionRule` instances.
- Crash isolation: an exception in a rule logs diagnostics and disables only that faulty rule, without corrupting other detectors or the event bus.
- Never republishes detections onto the event bus, preventing infinite evaluation loops.

### 3.3 Alert-Storm Suppression
- Collapses duplicate alerts under `(rule_id, scope_key)` within configurable `cooldown_seconds`.
- Admits first alert immediately; accumulates recurrence counts and evidence references during cooldown; emits summary detections on cooldown expiration.

---

## 4. Replay Engine & Replay Determinism

Cortex includes a complete, deterministic `ReplayEngine` capable of reading golden observation fixtures and verifying reproducible event sequences and detection alerts across multiple runs.
