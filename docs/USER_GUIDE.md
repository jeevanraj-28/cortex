# Cortex v0.2.0 User & Operator Guide

Cortex is a local-first, event-driven intelligence layer that observes system state, generates structured telemetry events across two bounded lanes, and evaluates transparent, evidence-linked detection rules.

---

## 1. Installation & Environment

Run Cortex using the CLI entry point or python module:
```bash
cortex --help
python -m cortex_v1.cli --help
```

---

## 2. Core CLI Commands

### 2.1 Diagnostics & Health
- **Check host capabilities and permissions**:
  ```bash
  cortex doctor
  cortex doctor --json
  ```
- **Display scheduler and observer health**:
  ```bash
  cortex status
  cortex status --json
  ```

### 2.2 Event Stream Inspection (Phase 2)
- **Tail recent promoted events**:
  ```bash
  cortex events tail --count 20
  cortex events tail --lane critical
  cortex events tail --lane metric --json
  ```
- **View event bus and buffer telemetry**:
  ```bash
  cortex events stats
  cortex events stats --json
  ```

### 2.3 Detection Engine & Alerts (Phase 2)
- **Tail recent detections**:
  ```bash
  cortex detect tail --count 10
  cortex detect tail --severity high
  cortex detect tail --json
  ```
- **View detector and alert-storm suppressor statistics**:
  ```bash
  cortex detect stats
  cortex detect stats --json
  ```

### 2.4 Deterministic Scenario Replay (Phase 2)
- **Replay recorded golden scenarios**:
  ```bash
  cortex replay tests/golden/rapid_spawn.json
  cortex replay tests/golden/cpu_spike.json --json
  ```

---

## 3. The Six Detection Rules (v0.2.0)

| Rule ID | Name | Trigger Condition | Limitations |
|---|---|---|---|
| `rapid_spawn.v1` | Rapid Process Spawn | $\ge N$ instances of same executable image started in $T$ seconds | Does not observe child intent or arguments; build tools may trigger legitimately. |
| `short_lived.v1` | Short-Lived Process Storm | $\ge N$ process exits with lifetime $\le M$ seconds for same image | Transience may be normal for fast CLI utilities or short worker jobs. |
| `spike.v1` | Metric Spike | Metric exceeds $\mu + k\sigma$ z-score excursion with $\ge S$ baseline samples | Assumes normal distribution; baseline drifts over long phases. |
| `conn_surge.v1` | Connection Surge | $\ge N$ network sockets opened in $T$ seconds | Cannot distinguish bursty API usage from anomalous surge; confidence degrades without attribution. |
| `flapping.v1` | Threshold Flapping | $\ge N$ state transitions across threshold in $T$ seconds | Does not resolve root cause of oscillating workloads. |
| `pressure_comb.v1` | Pressure Combination | Concurrent CPU threshold excursion + non-normal Memory pressure | Correlates concurrent domain metrics; does not establish causal direction. |

---

## 4. Replay & Reproducibility Guarantee

All Cortex detections and events are bit-for-bit replay deterministic. Given identical observation sequences and timestamps, Cortex will emit identical event IDs, detection IDs, and canonical JSON output.
