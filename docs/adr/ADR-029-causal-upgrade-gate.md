# ADR-029: The Causal-Upgrade Gate and Controlled Reachability of CONCLUDED

## Status
Accepted

## Context
Phase 4 made `EpistemicLevel.CONCLUDED` unreachable by construction to prevent unfounded causal claims before Phase 5 grounding was built. Phase 5 introduces reasoned assessments, but causal conclusions require stringent evidence proof to prevent correlation from masquerading as causation.

## Decision
1. **Single Lifting of Phase 4 Unreachability**: `CONCLUDED` is reachable **only** through the 5-precondition Causal-Upgrade Gate in `reasoning/claims.py`.
2. **Five Mandatory Preconditions**:
   - (a) Multi-kind evidence (at least 2 distinct evidence kinds present).
   - (b) Strong correlation score ($\ge 10$ out of 12).
   - (c) Recurrence verified (`seen \ge 3`).
   - (d) All cited evidence references resolve cleanly (0 unresolved references).
   - (e) Zero capability gaps for the attributing capability.
3. **Automatic Downgrade**: Failing any single precondition automatically downgrades a `CONCLUDED` claim to `HYPOTHESIS` with a specific cap identifier (e.g. `CAP_CAUSAL_WEAK_CORRELATION`, `CAP_CAUSAL_NOT_RECURRENT`).

## Rejected Alternatives
1. **Allowing Model to Assert Causal Certainty Directly**:
   - Rejected: Models frequently assert strong causality based on simple temporal sequence ("post hoc ergo propter hoc").
2. **Permanent Unreachability of CONCLUDED**:
   - Rejected: Legitimate multi-factor recurrence and correlated evidence should be able to produce grounded conclusions.

## Consequences
- **Positive**: Causal claims are backed by mathematical correlation, historical recurrence, and complete evidence.
- **Negative**: High threshold means most outputs will remain at `HYPOTHESIS` or `CORRELATED` level.
