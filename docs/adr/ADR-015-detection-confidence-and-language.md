# ADR-015: Detection Confidence Model & Language Discipline

## Status
Accepted

## Date
2026-08-23

## Context

Cortex Phase 2 adds a detection engine that evaluates deterministic rules over windowed events. Every detection must carry a confidence level and a human-readable summary. Two design decisions are coupled:

1. **How is confidence represented?** Numeric percentages invite false precision ("73% confident") and imply a statistical model that does not exist. Cortex rules are threshold-and-pattern matchers, not probabilistic classifiers.
2. **What language is permitted in summaries and limitations?** A detection summary that says "malware detected" or "this caused the crash" makes claims Cortex cannot support. Causal language and security-theatre vocabulary create liability, erode trust, and mislead operators.

## Decision

### Ordinal confidence: `NONE | LOW | MEDIUM | HIGH`

Confidence is an **ordinal enum**, never a percentage, never a float.

| Level | Meaning | Typical use |
|-------|---------|-------------|
| `NONE` | No confidence can be assigned | Reserved; not currently used by any rule |
| `LOW` | Pattern observed but baseline is limited or the signal is weak | `unusual_outbound.v1` — first observation is not evidence |
| `MEDIUM` | Pattern is clear with reasonable baseline | `repeated_crash.v1`, `startup_failure.v1`, `spike.v1` with 20–59 baseline samples |
| `HIGH` | Directly measured state change or strong statistical evidence | `threshold_breach.v1` — it's a measured fact; `spike.v1` with ≥60 baseline samples |

**No rule may dynamically compute a numeric confidence.** The mapping from rule conditions to confidence level is fixed in the rule implementation and documented in this ADR. Changing a rule's confidence level requires updating this ADR.

### Detections must state limitations

Every `Detection` carries a `limitations: tuple[str, ...]` field with `len >= 1`. This is enforced by `__post_init__`. A rule that cannot articulate what it does not know is not ready to ship.

### Forbidden vocabulary (enforced by automated test)

The following terms are **forbidden** (case-insensitive, word-boundary matched) in any string literal under `src/cortex_v1/core/detection/` and in any `summary` or `limitations` field in golden detection fixtures:

**Causal language:**
`caused`, `causing`, `because`, `due to`, `root cause`, `responsible for`, `led to`, `resulted in`

**Security-theatre language:**
`malware`, `malicious`, `virus`, `trojan`, `attack`, `attacker`, `hacker`, `intrusion`, `breach`, `exfiltrat`

**False certainty:**
`definitely`, `certainly`, `proves`, `proven`, `guaranteed`, `obviously`, `clearly indicates`

**Allowed and encouraged alternatives:**
`observed`, `correlated with`, `preceded`, `followed`, `co-occurred with`, `candidate contributor`, `unusual`, `not previously observed`, `insufficient evidence`

This vocabulary list lives **in the test file only** (`tests/test_lint_language_discipline.py`), never in `src/`. The test AST-walks all `.py` files under `src/cortex_v1/core/detection/`, collects `ast.Constant` string values, and checks each against the forbidden list.

### Correlation is never causation

Detections describe **observations and patterns**, not explanations. Examples:

| ❌ Never write | ✅ Write instead |
|----------------|------------------|
| "High CPU caused chrome.exe to crash" | "chrome.exe exited 4 times within 10 min; CPU was above 85% during 3 of those intervals" |
| "Malicious outbound connection detected" | "Outbound connection to an endpoint not previously observed for this process" |
| "This proves the disk is failing" | "Disk write latency exceeded baseline + 3σ; insufficient evidence to attribute a source" |

## Rejected Alternatives

### Numeric confidence (0.0–1.0 or 0–100%)
Rejected because Cortex rules are deterministic pattern matchers, not probabilistic models. A percentage implies calibration that does not exist and invites cargo-cult comparison ("is 73% > 71%?"). Ordinal levels make the coarseness explicit.

### No mandatory limitations field
Rejected because every rule has blind spots (sampling interval, process lifetime, baseline window size). Omitting them is dishonest. The `len >= 1` invariant forces the rule author to think about what the rule cannot know.

### Runtime vocabulary checking in production code
Rejected because the forbidden-word list is a development-time guard, not a runtime concern. Putting it in `src/` would make the lint test flag itself. The test-only location keeps the guard clean and the production code focused.

### Allowing "LOW" confidence to be raised by `unusual_outbound.v1` under certain conditions
Rejected because a first observation of an endpoint is never strong evidence of anything. The confidence is hard-coded to `LOW` with no code path to raise it. This prevents future rule modifications from silently escalating a weak signal into a strong claim.

## Consequences

- Confidence levels are coarse, honest, and stable across rule versions.
- Every detection states what it cannot know, which builds operator trust.
- Forbidden vocabulary is enforced by CI, not by hope or code review.
- Summaries describe observations, not explanations — Cortex never claims to know *why* something happened.
- Adding a new confidence level or changing a rule's level requires an ADR update, creating a paper trail.
