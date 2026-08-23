# ADR-014: Event Bus Overflow Policy

## Status
Accepted

## Date
2026-08-23

## Context

Cortex Phase 2 introduces an in-memory event bus that moves events from observation promoters to detection rules and operator-facing buffers. The bus must handle two fundamentally different traffic types with different loss tolerances:

1. **Lifecycle events** (process started/exited, connection opened/closed): loss means a detection rule may miss a pattern entirely. These are low-volume but high-value.
2. **Metric-state events** (CPU threshold crossed, memory pressure changed, disk activity changed): higher volume, and a newer value for the same metric supersedes an older one. Losing an intermediate sample is tolerable if the latest state is preserved.

The core tension is: **how does the bus behave when a subscriber cannot keep up?**

## Decision

### Two lanes: `CRITICAL` and `METRIC`

- **`CRITICAL` lane** (process and network events): applies bounded backpressure. If a subscriber's queue is full, the publisher awaits briefly (configurable timeout, default 2.0s). If the timeout expires, the subscriber is **quarantined** (stops receiving, drops counted and logged at ERROR). The event is still delivered to all non-quarantined subscribers. A critical event may be lost only to a subscriber that has already been declared broken, and that loss is always counted and logged.

- **`METRIC` lane** (CPU, memory, disk events): never blocks the publisher. If a subscriber's queue is full, the bus first attempts to **coalesce** the new event into an existing queued event of the same type and actor/resource identity (replacing with the newer value and incrementing `coalesced_count`). If no coalesceable match exists, the **oldest** event is evicted. Every coalescing and every drop increments a counter. No metric event is ever silently lost.

### Per-subscriber queues

Each subscriber has its own bounded queue. One slow subscriber cannot stall the bus or delay delivery to other subscribers. Fan-out is independent. Each subscriber's consumer runs in its own `asyncio.Task`.

### Observable overflow

`BusStatsSnapshot` reconciles: `events_published = events_delivered + events_coalesced + events_dropped + events_in_queue`. This invariant is tested. A human running `cortex bus` can see exactly where events went.

### Handler isolation

A handler exception is caught, logged with the `event_id`, and increments `handler_failures`. After `max_consecutive_failures` consecutive failures, the subscriber is quarantined. A successful handle resets the consecutive failure counter. The bus never propagates a handler exception to the publisher.

## Rejected Alternatives

### Unbounded queues
Rejected because unbounded queues violate §A rule 3 ("bounded everything") and would allow memory exhaustion if a subscriber stalls permanently. This is the most common cause of daemon OOM in production observation systems.

### Single lane (uniform policy)
Rejected because lifecycle events and metric events have fundamentally different loss tolerances. Applying backpressure to metrics would stall observation under load. Applying drop-oldest to lifecycle events would silently lose process exits, making detection rules unreliable.

### Drop-newest (instead of drop-oldest) for metric lane
Rejected because the newest event carries the most current system state. In a metric-state bus (not a metric-value bus), the latest state change is always more informative than an older one. Keeping the oldest and dropping the newest would mean the subscriber sees stale state.

### Global queue (shared across subscribers)
Rejected because a single slow consumer would either block all consumers (head-of-line blocking) or force drops that affect fast consumers. Per-subscriber queues are more memory but provide total isolation.

## Consequences

- Every event is accounted for: delivered, coalesced, dropped, or in-queue.
- Critical events have strong delivery guarantees (loss only to broken subscribers, always counted).
- Metric events trade older values for freshness under load, which is correct for state-change semantics.
- The bus has O(subscribers × queue_size) memory footprint, bounded by configuration.
- Operator can diagnose bus health via `cortex bus` and `BusStatsSnapshot`.
