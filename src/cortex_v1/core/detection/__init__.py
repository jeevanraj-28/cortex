"""Cortex Phase 2 — Detection engine package.

Contains detection contracts, event window, detector protocols, and detection engine.
"""
from __future__ import annotations

from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.detection.engine import (
    DetectionEngine,
    DetectionSuppressor,
    Detector,
)
from cortex_v1.core.detection.window import (
    EventWindow,
)

__all__ = [
    "Severity",
    "Confidence",
    "EvidenceKind",
    "EvidenceRef",
    "Detection",
    "Detector",
    "DetectionSuppressor",
    "DetectionEngine",
    "EventWindow",
]
