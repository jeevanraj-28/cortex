# Cortex v1.0 User & Operator Guide

Cortex is a local-first, event-driven intelligence layer that observes system state, promotes structured telemetry events across two bounded lanes, evaluates transparent evidence-linked detection rules, correlates events into behavioral episodes, and provides a queryable timeline backed by SQLite with strict retention honesty.

---

## 1. Installation & Environment

Run Cortex using the CLI entry point or Python module:
```bash
cortex --help
python -m cortex_v1.cli --help
```

To run Cortex as a continuous daemon or for a fixed duration:
```bash
cortex run
cortex run --duration 60
```

---

## 2. Core Operator CLI Commands

### 2.1 Diagnostics, Health & Status
- **Check host capabilities, permissions, and mechanisms**:
  ```bash
  cortex doctor
  cortex doctor --json
  ```
- **Display scheduler, observer health, and persistence telemetry**:
  ```bash
  cortex status
  cortex status --json
  ```

### 2.2 Chronological Timeline Queries (§F.12)
Query the chronological timeline with keyset pagination and retention coverage metadata:
- **Range query with honesty banner**:
  ```bash
  cortex timeline --from 2026-08-23T10:00:00Z --to 2026-08-23T12:00:00Z
  cortex timeline --from 2026-08-23T10:00:00Z --to 2026-08-23T12:00:00Z --json
  ```
- **Filter by actor or event type**:
  ```bash
  cortex timeline --from 2026-08-23T10:00:00Z --to 2026-08-23T12:00:00Z --actor "pid:1234@1700000000.000000"
  cortex timeline --from 2026-08-23T10:00:00Z --to 2026-08-23T12:00:00Z --type "process.started"
  ```
- **Keyset pagination**:
  ```bash
  cortex timeline --from 2026-08-23T10:00:00Z --to 2026-08-23T12:00:00Z --limit 20 --cursor "<cursor_token>"
  ```

### 2.3 Episode Correlation & Inspection (§F.11)
- **List behavioral episodes**:
  ```bash
  cortex episodes
  cortex episodes --state open
  cortex episodes --state closed --since 2026-08-23T00:00:00Z --json
  ```
- **Inspect detailed episode evidence and provenance**:
  ```bash
  cortex episode <episode_id>
  cortex episode <episode_id> --json
  ```
- **Find structurally similar episodes**:
  ```bash
  cortex similar <episode_id>
  cortex similar <episode_id> --limit 5 --json
  ```

### 2.4 Pattern Recurrence (§F.12)
- **Query three-valued recurrence answer (`yes`, `no_within_retention`, `unknown_insufficient_coverage`)**:
  ```bash
  cortex recurrence --rule rapid_spawn.v1 --scope "img:worker.exe"
  cortex recurrence --rule rapid_spawn.v1 --scope "img:worker.exe" --json
  ```

### 2.5 Deterministic Replay (§F.13)
- **In-memory scenario file replay**:
  ```bash
  cortex replay tests/golden/rapid_spawn.json
  cortex replay tests/golden/rapid_spawn.json --json
  ```
- **Stored database evidence replay**:
  ```bash
  cortex replay --from 2026-08-23T10:00:00Z --to 2026-08-23T11:00:00Z
  cortex replay --from 2026-08-23T10:00:00Z --to 2026-08-23T11:00:00Z --allow-schema-drift --json
  ```

### 2.6 Storage Database Maintenance (§F.7, §F.8)
- **Display storage telemetry and row counts**:
  ```bash
  cortex db stats
  cortex db stats --json
  ```
- **Perform WAL checkpoint**:
  ```bash
  cortex db checkpoint
  cortex db checkpoint --json
  ```
- **Run SQLite integrity check**:
  ```bash
  cortex db integrity-check
  cortex db integrity-check --json
  ```
- **Prune expired data according to retention policy**:
  ```bash
  cortex db prune --dry-run
  cortex db prune --confirm
  ```

### 2.7 Internal Resource & Budget Telemetry (§F.14, ADR-012)
- **Display self-resource consumption against ADR-012 budget (<0.5% CPU, <45MB RSS)**:
  ```bash
  cortex self
  cortex self --json
  ```

### 2.8 Event Stream & Detection Tail
- **Inspect events and detections from database or ring buffer**:
  ```bash
  cortex events tail --count 20 --source db
  cortex events tail --count 20 --source ring
  cortex detect tail --count 10 --source db
  cortex detect tail --count 10 --source ring
  ```

---

## 3. Retention Honesty Principle

Every timeline, episode, or event query in Cortex includes a mandatory **Retention Coverage Window** header in human output:
```text
Retained window: 2026-08-16T10:00:00+00:00 to 2026-08-23T10:00:00+00:00. Records outside this window were removed by retention, not absent from the system.
```
When a query requested range extends beyond the earliest retained record, Cortex explicitly flags:
```text
PARTIAL COVERAGE: requested range starts 3d before the earliest retained record
```
Cortex never answers "nothing happened" when it simply lacks data due to retention.
