# ADR-012 — Split Resource Budget

**Status:** Accepted
**Date:** 2026-08-22
**Deciders:** Project Lead
**Depends on:** ADR-007 (Lightweight by Design)

## Context

ADR-007 sets a resource target of < 0.5% CPU idle and < 30 MB RAM idle for
Cortex as a whole. Phase 1 introduces five polled observers and a scheduler.
Future phases will add persistence (SQLite), detection engines, episode
correlation, and eventually a local reasoning layer.

A single budget for the complete stack makes Phase 1 either too tight (if held
to the full-stack target) or unmeasurable (if deferred until all phases exist).

## Decision

Phase 1's resource budget applies to the **headless collector only** (observers
+ scheduler, no persistence, no detection, no AI):

| Metric        | Target      | Measurement Method            |
|---------------|-------------|-------------------------------|
| Idle CPU      | < 0.5%      | Mean over 60 s idle, via `psutil.Process(os.getpid()).cpu_percent()` sampled at 1 s |
| Idle RSS      | < 45 MB     | Peak RSS over 60 s idle, via `psutil.Process(os.getpid()).memory_info().rss` |

The 45 MB RSS ceiling (up from ADR-007's 30 MB for the full stack) accounts for
the Python runtime baseline and psutil's own footprint.

## How to Measure

An integration test (`@pytest.mark.integration`) runs the collector idle for
60 seconds and reports the real numbers. The test **reports** the result even
if the target is missed — it does not adjust the measurement to pass. The
measured values are recorded in `docs/IMPLEMENTATION_STATUS.md`.

## Consequences

- Every new observer or scheduler feature must justify its incremental resource
  cost.
- The 45 MB ceiling may need revision if psutil's baseline changes or if future
  platform adapters have different footprints — that revision requires a new ADR.
- The full-stack budget from ADR-007 (< 0.5% CPU, < 30 MB) is not superseded;
  it applies to the eventual production build including persistence and
  detection. That measurement is deferred to the phase that adds those layers.

## Alternatives Rejected

- **Use ADR-007 targets unchanged:** The Python runtime + psutil alone approach
  20–30 MB RSS before any Cortex code runs. Applying the 30 MB ceiling to
  the collector alone would force premature optimisation or dishonest reporting.
- **No budget in Phase 1:** Defeats the purpose of ADR-007. Resource discipline
  starts from the first observer.

## How to Revisit

When Phase 5 (persistence) lands, create a new ADR that defines the full-stack
budget including SQLite, detection, and episode storage, measured end-to-end.
