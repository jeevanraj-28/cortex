# ADR-027: Evidence Package as Sole Model Input Surface with Ordinal IDs

## Status
Accepted

## Context
Language models provided with unbounded database access, raw logs, or long UUID identifiers frequently hallucinate identifier strings, produce typographical citation errors that mimic valid IDs, and fail under prompt token bloat.

## Decision
1. **Sole Model Input Surface**: The model is provided exclusively with a bounded, canonical `EvidencePackage`. The model has no access to SQLite or raw logs.
2. **Package-Local Ordinal IDs**: Every evidence item in the package is assigned a deterministic, ordinal identifier (`ev-0001`, `ev-0002`, ...). The package maintains an internal index mapping ordinal IDs to real store identifiers.
3. **Hard Budget Enforcement**: The package builder enforces strict item caps (`max_items=40`) and character budgets (`max_package_chars=24000`), raising `EvidenceBudgetExceeded` if exceeded rather than silently truncating.
4. **Mandatory Evidence Gaps**: Every package contains at least one explicit gap item (`EvidenceGap`) recording unprobed or unobserved capabilities.

## Rejected Alternatives
1. **Raw Database Access for Models (Text-to-SQL)**:
   - Rejected: Unbounded queries, prompt injection risk, and lack of deterministic bounding.
2. **Passing Real UUIDs to Model**:
   - Rejected: Small models frequently alter characters in 36-character UUIDs, making citation validation unreliable.

## Consequences
- **Positive**: Strict input bounding, trivial citation validation via package index, and deterministic package fingerprints.
- **Negative**: Package building pre-processing step required before inference.
