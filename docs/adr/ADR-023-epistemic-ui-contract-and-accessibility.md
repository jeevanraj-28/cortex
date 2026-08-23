# ADR-023: Epistemic UI Contract and Accessibility

## Status
Accepted

## Context
Telemetry tools often collapse distinct epistemological states (e.g. what was directly measured vs what was statistically inferred) into a single generic alert or confidence score. Furthermore, reliance on color alone for status indicators harms accessibility for colorblind users and low-color terminals.

## Decision
1. **Four Epistemic Levels**:
   - `OBSERVED`: Directly measured facts supported by concrete telemetry events and payloads.
   - `CORRELATED`: Temporal or spatial association between two or more observed events.
   - `HYPOTHESIZED`: Potential interpretation or plausible pattern consistent with evidence.
   - `CONCLUDED`: Firm, final causal conclusion (**unreachable in Phase 4**; reserved for verified ground truth).
2. **Strict Downgrade-Only Policy**: The presentation layer can only downgrade certainty when evidence is missing or retention is partial, never upgrade it.
3. **Ordinal Confidence**: Confidence is strictly ordinal (`None`, `Low`, `Medium`, `High`) derived from an integer rubric ($0 \le \text{score} \le 100$). Floating-point percentages (e.g. "87% confidence") are forbidden on all surfaces.
4. **Dual Glyphs and Text**: Every epistemic level and severity state renders as **glyph + text label** (e.g. `[● OBSERVED]`, `[▲ CORRELATED]`, `[? HYPOTHESIZED]`), ensuring full accessibility under colorblindness, monochrome displays, and text dumps.

## Rejected Alternatives & Reasons for Rejection
1. **Float-Based Probabilistic Confidence**:
   - Rejected because numbers like `87%` give a false veneer of mathematical precision when they are arbitrary heuristic sums.
2. **Color-Only Severity Badging**:
   - Rejected due to accessibility failures on non-RGB terminals and for red-green colorblind operators.

## Consequences
- **Positive**: Clear visual boundaries between fact and hypothesis; accessible across all terminal environments.
- **Negative**: Requires strict UI validation to ensure glyphs and labels are always paired.
