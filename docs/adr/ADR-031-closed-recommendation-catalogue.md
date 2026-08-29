# ADR-031: Closed Recommendation Catalogue and Model-Free Generation

## Status
Accepted

## Context
Allowing language models to author free-form recommendation text or suggest remediation actions directly leads to hallucinations, insecure advice (e.g. `chmod 777`, disabling firewalls), and uncontrollable action proposals.

## Decision
1. **Closed Recommendation Catalogue**: All recommendations are drawn from a pre-defined, reviewed, and static catalogue (`recommendations/catalogue.py`).
2. **Model-Free Generator**: The recommendation generator (`generate_recommendations`) is a pure function of the `EvidencePackage` and deterministic predicates. The generator module has zero imports from `reasoning/` and never reads model output.
3. **Investigation vs. Remediation**: Phase 5 recommendations are restricted to `INVESTIGATE` and `SAFE_DIAGNOSTIC` tiers. Destructive tiers are strictly excluded.

## Rejected Alternatives
1. **Model-Authored Recommendations**:
   - Rejected: Unpredictable and dangerous system advice that cannot be statically vetted.
2. **Dynamic Plugin-Authored Recommendations in Phase 5**:
   - Rejected: Kept closed to maintain deterministic safety proofs.

## Consequences
- **Positive**: Complete predictability of operator advice, zero risk of LLM hallucinated remediation commands.
- **Negative**: Recommendations are limited to scenarios defined in the catalogue.
