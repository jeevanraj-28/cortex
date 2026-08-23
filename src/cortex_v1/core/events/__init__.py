"""Cortex Phase 2 — Event backbone package.

Contains event envelope, typed payloads, canonical serialization,
deterministic ID generation, bounded two-lane event bus, and
observation-to-event promoters.

Package structure (populated in P2.1–P2.3):
  envelope.py       — Event dataclass, enums, registries
  payloads.py       — Typed payload dataclasses per EventType
  serialization.py  — canonical_json, fingerprint
  ids.py            — IdGenerator protocol + implementations
  bus.py            — Bounded two-lane event bus
  subscriber_queue.py — Per-subscriber queue with coalescing
  pipeline.py       — ObservationResult → Event routing
  promoters/        — Domain-specific sample promoters
  metric_series.py  — Bounded ring buffer for spike detection
  buffers.py        — In-memory recent-event and detection rings
"""
from __future__ import annotations

__all__: list[str] = []
