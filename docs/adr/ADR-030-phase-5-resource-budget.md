# ADR-030: Phase 5 Resource Budget and Inference Memory Accounting

## Status
Accepted

## Context
ADR-012 established the resource budget for Cortex daemon and TUI components. Phase 5 adds reasoning worker queues, evidence package assembly, and loopback HTTP communication with local model servers.

## Decision
1. **Explicit Inference Budget**:
   - `cortexd` idle RSS: $< 45$ MiB (Linux baseline; Windows baseline recorded as known limitation in `docs/BENCHMARKS.md`).
   - `cortexd` during inference: $< 60$ MiB.
   - `cortexd` idle CPU: $< 0.5\%$.
   - Evidence package build duration: $< 150$ ms for a 1-hour window.
2. **Model Process Isolation**: The external model server process (e.g. Ollama) runs out-of-process and is excluded from the Cortex daemon resource budget.
3. **Hard Read and Queue Bounds**: Response reading from model server is hard-capped at 256 KiB; reasoning worker queue is capped at `queue_maxsize=4`.

## Rejected Alternatives
1. **Including External Model Server in Daemon Budget**:
   - Rejected: Model weights (e.g. 4–8 GB) and GPU VRAM are external infrastructure managed by the operator.
2. **Unbounded Response Buffering**:
   - Rejected: A malfunctioning or compromised local model server could exhaust daemon memory by streaming gigabytes of tokens.

## Consequences
- **Positive**: Daemon remains lightweight and predictable during reasoning requests.
- **Negative**: Long model responses exceeding 256 KiB are truncated and rejected.
