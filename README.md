# Cortex v1.0.0

Local-first, event-driven intelligence layer for your system.

Cortex observes system state, records structured evidence, correlates timeline telemetry, and presents epistemically grounded assessments without natural language speculation or unproven causal claims.

---

## Core Philosophy

- **Local-first**: All data processing, SQLite storage, and HTTP API serving occur strictly on the local machine (`127.0.0.1`).
- **Read-only & Non-invasive**: Cortex never modifies the operating system — it only observes.
- **Epistemic Honesty**: Statements are categorized into strict epistemic levels (`OBSERVED`, `CORRELATED`, `HYPOTHESIS`, `INSUFFICIENT EVIDENCE`). Cortex never claims `CONCLUDED` causal certainty in Phase 4.
- **Traceable**: Every claim, metric, and timeline event is backed by 1-keystroke drill-down to raw observation IDs.
- **Fixed-Grammar**: Command palette operates over a deterministic EBNF grammar, rejecting prompt injections and free-text hallucination.
- **Lightweight**: Idle daemon RSS < 55 MiB, TUI RSS < 60 MiB, and sub-millisecond query latencies.

---

## Installation

```bash
# Install core package
python -m pip install -e .

# Install with TUI extras
python -m pip install -e .[tui]
```

---

## Usage

### 1. CLI Commands
```bash
# Start background daemon & loopback HTTP API
cortex start

# Query health & system metrics
cortex health
cortex system
cortex processes --top 10

# Query timeline, detections & episodes
cortex timeline --last 15m
cortex detections --last 1h
cortex episode <episode_id>

# Generate deterministic epistemic assessment
cortex explain --last 15m
cortex explain --episode <episode_id>

# Export evidence package
cortex export episode <episode_id> --out ./bundle.tar.gz

# Launch Terminal User Interface
cortex tui
```

### 2. HTTP REST API
The local API listens on `http://127.0.0.1:8787` with Bearer token authentication (`var/api_token`):
- `GET /v1/health`
- `GET /v1/capabilities`
- `GET /v1/observers`
- `GET /v1/system/summary`
- `GET /v1/processes/top`
- `GET /v1/timeline`
- `GET /v1/events/{id}`
- `GET /v1/detections`
- `GET /v1/episodes`
- `GET /v1/episodes/{id}`
- `GET /v1/evidence/{ref_id}`
- `GET /v1/self`
- `POST /v1/explain`

Detailed endpoint contracts are documented in [docs/API.md](docs/API.md).

### 3. Terminal User Interface (TUI)
- Interactive live dashboard with 6 specialized data panels.
- `[1]`–`[7]` section navigation, `Tab` cycling, `r` refresh, and `q` quit.
- `Enter` opens the **Evidence Drill-Down Modal** revealing backing telemetry and retention pruning reasons.
- `Cortex>` prompt parses fixed commands (`explain`, `timeline`, `filter`, `actor`, `refresh`, `quit`).

---

## Documentation

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — Comprehensive operator guide, epistemic badges, and panel workflows.
- [docs/API.md](docs/API.md) — Complete HTTP API contract reference and schema definitions.
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md) — Measured resource benchmarks on Windows 11 / Python 3.13.
- [docs/DEGRADATION.md](docs/DEGRADATION.md) — Complete 8-condition degradation matrix across CLI, API, and TUI.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Architectural invariants, process boundaries, and ADRs.
- [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) — Subsystem completion and test verification records.
