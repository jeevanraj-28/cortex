# ADR-028: Four-Layer Grounding Pipeline and One-Retry Rule

## Status
Accepted

## Context
Raw model outputs cannot be trusted for accuracy, valid JSON syntax, or evidence truthfulness. Relying on conversational prompt instructions alone to enforce grounding fails across small and fast models.

## Decision
1. **Four-Layer Pipeline**:
   - **Layer 1 (Constrain)**: JSON schema-constrained generation via provider API.
   - **Layer 2 (Parse & Validate)**: Strict parser rejecting unknown keys, floats in confidence, unbounded nesting, and non-JSON artifacts.
   - **Layer 3 (Ground)**: Mechanical claim validation — dropping any claim citing an evidence ID absent from the package index, and dropping any claim left with zero surviving references.
   - **Layer 4 (Policy Cap)**: Applying deterministic epistemic ceilings and language safety lints.
2. **Exactly One Retry Rule**: If Layer 2 rejects the response, exactly **one** retry is executed with the field-level rejection error appended. If the second attempt fails, the pipeline degrades immediately to `NullReasoner`.

## Rejected Alternatives
1. **Infinite or Multi-Attempt Retry Loops**:
   - Rejected: High latency overhead, potential daemon worker stall, and low marginal improvement.
2. **Prompt-Only Grounding (No Post-Processing)**:
   - Rejected: Models routinely hallucinate evidence IDs despite prompt instructions.

## Consequences
- **Positive**: Unreferenced claims are mechanically eliminated; failure modes degrade safely to deterministic templates.
- **Negative**: Adds processing overhead on the inference result path.
