# Cortex Reasoning Engine Specification & Architecture Guide

## Overview
The Cortex Reasoning Engine (§F.1–§F.9) adds bounded, local, epistemic explanation capabilities to Cortex. It analyses structured system observations that have already been recorded and verified, synthesizing observed facts, correlations, and causal hypotheses while remaining strictly isolated from system execution surfaces.

---

## 1. Core Operating Principles

1. **Local-First and Zero-Dependency (§F.1, ADR-026)**:
   - Inference uses `urllib.request` over loopback HTTP (`http://127.0.0.1:11434/api/generate`) with zero third-party ML SDKs.
   - Non-loopback communication is blocked by structural configuration checks (`allow_non_loopback_model = false`).
2. **Evidence Package as Sole Input Surface (§F.2, ADR-027)**:
   - The model never queries the database or OS directly.
   - All input arrives via a bounded, byte-frozen `EvidencePackage` (JSON-schema validated, SHA-256 fingerprinted).
   - Every package contains at least one explicit gap (`len(gaps) >= 1`).
3. **Dynamic Prompt Delimiters & Injection Defense (§F.8, §F.9)**:
   - Package contents are encapsulated within dynamic fences: `<<<CORTEX_DATA_<FINGERPRINT_PREFIX>>>> ... <<<CORTEX_END_<FINGERPRINT_PREFIX>>>>`.
   - Text is sanitized via `sanitize_for_prompt`: C0/C1 control characters stripped, bidi overrides removed, angle-bracket homoglyphs replaced, and prompt delimiter collisions neutralized.
4. **Strict JSON Parsing with Zero Float Tolerance (§F.5, §F.6)**:
   - Custom `json.JSONDecoder` rejects non-finite numbers (`NaN`, `Infinity`), trailing content, markdown code fences, and float confidence values.
   - Exactly one retry attempt is permitted with typed rejection feedback (`ParseRejectionReason` and field path).
5. **Four-Layer Grounding Pipeline (§F.6, ADR-028)**:
   - **Layer 1 (Reference Check)**: Claims citing non-existent evidence IDs are dropped; `dropped_unknown_evidence_id` is incremented.
   - **Layer 2 (Language Discipline)**: Claims containing ungrounded causal or promotional language (§H) are dropped; `dropped_language_violation` is incremented.
   - **Layer 3 (Causal-Upgrade Gate)**: Claims can only reach `CONCLUDED` if all five preconditions (§F.7, ADR-029) are simultaneously met.
   - **Layer 4 (Epistemic Policy)**: Epistemic confidence levels (`OBSERVED`, `CORRELATED`, `HYPOTHESIS`, `CONCLUSION`) are capped deterministically.

---

## 2. Epistemic Confidence Levels

| Level | Wire Value | Meaning | Preconditions |
|---|---|---|---|
| **OBSERVED** | `observed` | Directly measured telemetry record | Valid evidence ID citation |
| **CORRELATED** | `correlated` | Co-occurrence of two or more observations | Multi-evidence citation with temporal overlap |
| **HYPOTHESIS** | `hypothesis` | Plausible candidate explanation | Derived hypothesis requiring discriminating evidence |
| **CONCLUSION** | `conclusion` | Rigorously proven attribution | Must satisfy all 5 causal gate preconditions (§F.7) |

---

## 3. Causal-Upgrade Gate (§F.7, ADR-029)

A conclusion claim is upgraded to `CONCLUDED` if and only if **all five** preconditions evaluate to true:
1. `package.quality.confidence_band` is `HIGH` or `MEDIUM`.
2. Package contains multi-kind evidence (`len(unique_kinds) >= 2`).
3. Evidence correlation score meets the threshold (`max_correlation_score >= 10`).
4. Recurrence is observed and verified (`recurrence_seen_count >= 3`).
5. Zero attributing capability gaps exist for the target subsystem.

If any condition fails, the conclusion is deterministically downgraded to `HYPOTHESIS` with an explicit reason cap ID (e.g., `CAP_CAUSAL_NOT_RECURRENT`, `CAP_CAUSAL_UNSUPPORTED`, `CAP_CAUSAL_WEAK_CORRELATION`).

---

## 4. Honest Absence & Degradation

When the model is disabled, unreachable, or hung:
- `NullReasoner` generates structured fallback outputs indicating `NOT_CONFIGURED`, `UNREACHABLE`, or `TIMED_OUT`.
- The system presentation degrades cleanly without runtime exceptions or blocking telemetry collection.
