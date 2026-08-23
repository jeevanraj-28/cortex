# ADR-024: Mockup Deviations and Product Grounding

## Status
Accepted

## Context
Early UI mockups explored various exploratory designs, natural language prompt bars, and diagnostic badges. Before implementing Phase 4, each element of the mockup was audited against Cortex's core principles: local-first execution, epistemic honesty, evidence traceability, and deterministic non-AI evaluation.

## Decision
We formally adopt the following deliberate deviations from the initial conceptual mockups:

1. **`CURRENT DIAGNOSIS` → `CURRENT ASSESSMENT`**:
   - *Rationale*: "Diagnosis" implies medical/definitive causal certainty which automated observation without kernel-level root cause tracing cannot guarantee. "Assessment" accurately reflects a structured evaluation of available evidence.
2. **Removal of Natural Language Free-Text Prompt Bar**:
   - *Rationale*: Phase 4 has zero AI, zero embeddings, and zero LLMs. A free-text search bar would imply natural language reasoning capability. It is replaced by a structured `Cortex>` Command Palette with fixed grammar and exact commands.
3. **Addition of Mandatory Retention Honesty Banner**:
   - *Rationale*: A query over a time range before the earliest retained event must state "PARTIAL COVERAGE: requested range extends before earliest retained record" rather than implying that no activity occurred.
4. **Separation of Missing Evidence Panel**:
   - *Rationale*: Missing evidence is promoted to a first-class visible panel rather than hidden in metadata, explicitly showing what observations were missing, pruned, or unmeasured.
5. **No AI/Model Badges**:
   - *Rationale*: All badges in Phase 4 reflect deterministic engine outputs (`[RULE-BASED]`, `[EVIDENCE-LINKED]`, `[NULL-REASONER]`), avoiding any misleading "AI Powered" labels.

## Rejected Alternatives & Reasons for Rejection
1. **Retaining Mockup "Diagnosis" Label**:
   - Rejected because it violates epistemic honesty (§A Prime Directive 4).
2. **Fake Natural Language Search Bar with Regex Fallbacks**:
   - Rejected because it deceives the operator into believing natural language comprehension is present.

## Consequences
- **Positive**: Complete alignment between visual representation and underlying engine capabilities; avoids over-promising and operator confusion.
- **Negative**: Visual layout deviates from early concept mockups in favor of rigorous evidence displays.
