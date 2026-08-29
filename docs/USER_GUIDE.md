# Cortex User Guide (v1.0.0 / Phase 4)

Welcome to the **Cortex** operator guide. This guide explains how to operate the Cortex daemon, interact with the Terminal User Interface (TUI), understand epistemic assessments, inspect backing evidence, and execute palette commands.

---

## 1. Quick Start

### 1.1 Starting the Daemon
```bash
# Start the Cortex live daemon (runs continuously)
cortex run

# Or run for a fixed duration (e.g. 60 seconds)
cortex run --duration 60

# Verify daemon and observer health
cortex status
```


### 1.2 Launching the TUI
```bash
# Launch the interactive Textual terminal user interface
cortex tui

# Or connect to a custom URL / token
cortex tui --url http://127.0.0.1:8787 --token <token>
```

> [!NOTE]
> Minimum terminal window dimensions for the TUI are **100 columns × 30 rows**. If your terminal is smaller, an explicit resize overlay will be displayed.

---

## 2. Navigating the TUI

The Cortex TUI layout is divided into three primary regions:
1. **Header Bar**: Displays daemon health (`OK`/`DOWN`), storage status (`OK`/`DEGRADED`), retention window coverage, and permanent reasoning status badge (`REASONING: OFFLINE (deterministic)`).
2. **Navigation Sidebar**: Quick access to sections (`[1] Overview`, `[2] Timeline`, `[3] Episodes`, `[4] Processes`, `[5] Errors`, `[6] System`, `[7] Self`).
3. **Data Grid**: 6 responsive live data panels.
4. **Command Palette (`Cortex>`)**: Fixed-grammar command execution prompt.

### Keybindings
- `1` – `7`: Switch active navigation tab.
- `Tab` / `Shift+Tab`: Cycle focus between data panels.
- `Enter`: Inspect backing evidence for the focused panel/claim.
- `r`: Trigger an immediate background refresh of all panels.
- `?`: Display command palette syntax and keymap help.
- `q`: Exit the TUI.

---

## 3. The Epistemic Contract

Cortex adheres to strict epistemic honesty. Every statement produced by the explanation engine is classified into one of four verified levels:

| Level | Badge Glyph | Meaning |
|---|---|---|
| **OBSERVED** | `● OBSERVED` | A direct metric or event recorded by observers with at least one direct backing reference. |
| **CORRELATED** | `◈ CORRELATED` | Two or more recorded items sharing a verified temporal or process-identity relation. |
| **HYPOTHESIZED** | `◇ HYPOTHESIS` | A candidate correlation with stated alternative explanations and missing evidence lists. |
| **INSUFFICIENT** | `○ INSUFFICIENT EVIDENCE` | Available evidence is inadequate to support a correlation. **Names no actor and offers no cause.** |
| **CONCLUDED** | — | **Strictly unreachable in Phase 4.** |

### Confidence Bands
Confidence is strictly expressed as ordinal bands (**Low**, **Medium**, **High**, **Inconclusive**). Cortex never displays speculative percentage numbers next to confidence.

---

## 4. Evidence Drill-Down

Every claim, process row, and timeline event exposes backing evidence references. 

- Press `Enter` on `CURRENT ASSESSMENT` to open the **Evidence Drill-Down Modal**.
- The modal reveals:
  - **Kind**: `OBS` (Observation), `EVT` (Timeline Event), `DET` (Detection), `EP` (Episode).
  - **ID**: Canonical identifier.
  - **Occurred At**: UTC timestamp.
  - **Resolution**: `resolved`, `pruned_by_retention`, or `reference_not_found`.
  - **Details / Reason**: Direct excerpt or explicit pruning reason.

---

## 5. Command Palette Grammar

The `Cortex>` prompt at the bottom of the interface accepts instructions strictly formatted according to the fixed grammar (§F.15.2):

| Command Example | Action |
|---|---|
| `help` or `?` | Display valid command syntax. |
| `explain last 15m` | Generate epistemic assessment over the last 15 minutes (max 1h). |
| `explain episode ep-12345678` | Generate assessment for a specific episode. |
| `timeline last 5m` | Display timeline events for the past 5 minutes. |
| `actor 4812` | Filter timeline and metrics for PID 4812. |
| `actor 4812 started 2026-08-28T04:00:00Z` | Precise actor lookup using (PID, start_time) identity. |
| `filter type process_spawned` | Filter live event stream to specified event type. |
| `filter clear` | Clear active stream filters. |
| `refresh` | Immediately refresh all panel data. |
| `quit` or `exit` | Terminate the TUI session. |

---

## 6. What Cortex Will Never Do

1. **Never Hallucinate**: No natural language guessing or LLM free-text inference.
2. **Never Fabricate Data**: Missing or unprobed metrics render `NOT_MEASURED` or `REQUIRES_ELEVATION`, never `0` or blank.
3. **Never Confuse Process Identity**: Processes are tracked strictly by `(PID, start_time)` tuple, preventing false attribution across PID recycling.
4. **Never Interpolate Gaps**: Sparklines render missing data as true gaps, never fake connecting lines.
