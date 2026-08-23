# ADR-022: Deterministic Explanation Engine and Template Catalogue

## Status
Accepted

## Context
Phase 4 requires generating human-readable explanations and assessments from stored evidence without employing AI or language models. Ad-hoc string concatenation or unconstrained f-strings introduce risks of accidental causal claims, hallucinated confidence numbers, inconsistent vocabulary, and internationalization barriers.

## Decision
1. **Deterministic Explanation (`NullReasoner`)**: Assessments are produced via pure functional evaluation over stored evidence:
   - Facts: Exact chronological sequence of observed events and detections.
   - Correlations: Deterministic integer-scored temporal couplings ($1 \le \text{score} \le 10$).
   - Recurrence: Historical pattern lookups over the retained window.
   - Missing Evidence: Derived gaps in observations, unmonitored capabilities, or retention cutoffs.
   - Conclusion: Emits `INSUFFICIENT_EVIDENCE` whenever evidence is incomplete.
2. **Centralized Template Catalogue**: Every user-visible sentence, label, title, banner, and message is catalogued as a versioned `TemplateId` enum entry with typed slots in `presentation/templates.py`.
3. **AST Lint Guard**: An AST linter enforces that modules under `presentation/`, `api/`, `client/`, and `tui/` never construct user-visible strings through ad-hoc f-strings or concatenation. All strings are produced by `render_template(template_id, **slots)`.

## Rejected Alternatives & Reasons for Rejection
1. **LLM / SLM Prompting in Phase 4**:
   - Rejected: Phase 4 has zero AI by design. The deterministic explanation path is the permanent foundation that later phases build upon.
2. **Ad-hoc Inline Format Strings**:
   - Rejected because free-form formatting leads to language drift, causal speculation ("process crashed because of CPU spike"), and unverifiable confidence claims.

## Consequences
- **Positive**: Complete determinism, zero hallucination, strict adherence to evidence, and rigorous language discipline.
- **Negative**: All new user-facing messages must be registered in the template catalogue before use.
