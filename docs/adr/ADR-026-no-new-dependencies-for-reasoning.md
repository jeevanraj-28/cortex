# ADR-026: No New Dependencies for Reasoning (Supersedes Pydantic Clause of ADR-013)

## Status
Accepted (Supersedes the Pydantic library clause of ADR-013; retains grounding architecture)

## Context
ADR-013 established a three-layer AI grounding architecture requiring schema-constrained generation, structured validation, and deterministic policy capping. However, ADR-013 prescribed `pydantic` for Layer 2 validation. Introducing Pydantic or external LLM client SDKs (`openai`, `ollama-python`, `transformers`) adds substantial binary overhead, complex C-extension dependencies, and increases the resident memory footprint beyond the strict daemon budgets established in ADR-012 (<45 MiB).

## Decision
1. **Zero New Runtime Dependencies**: Cortex Phase 5 introduces **zero** third-party packages.
2. **Standard Library Model Transport**: Communication with local model servers (e.g. Ollama) is implemented exclusively via Python standard library `urllib.request` over loopback HTTP (`127.0.0.1`).
3. **Frozen Dataclasses + Strict JSON Parser**: Model response validation is implemented using `@dataclass(frozen=True, slots=True)` with `__post_init__` assertion rules and a hand-crafted strict JSON parser enforcing length, depth, and type bounds without Pydantic.

## Rejected Alternatives
1. **Adding Pydantic**:
   - Rejected: Heavy dependency chain conflicting with minimal footprint and zero-external-dependency policy.
2. **In-Process LLM Inference (e.g. llama-cpp-python, ONNX)**:
   - Rejected: Massive binary weights, GPU memory allocations, and threading conflicts that violate daemon isolation.

## Consequences
- **Positive**: Clean zero-dependency build, predictable memory footprint, full compatibility across all Python 3.11+ platforms.
- **Negative**: Requires explicit hand-written validation logic for JSON schemas and fields.
