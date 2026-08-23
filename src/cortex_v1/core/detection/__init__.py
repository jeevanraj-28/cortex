"""Cortex Phase 2 — Detection engine package.

Contains detection contracts, event window, detector protocols, detection engine,
the six core detection rules, and alert-storm suppression.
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
from cortex_v1.core.detection.rules import (
    ConnectionSurgeRule,
    MetricSpikeRule,
    PressureCombinationRule,
    RapidProcessSpawnRule,
    ShortLivedProcessStormRule,
    ThresholdFlappingRule,
    generate_rule_detection_id,
)
from cortex_v1.core.detection.suppression import (
    AlertStormSuppressor,
)
from cortex_v1.core.detection.window import (
    EventWindow,
)

__all__ = [
    # contracts
    "Severity",
    "Confidence",
    "EvidenceKind",
    "EvidenceRef",
    "Detection",
    # engine & window
    "Detector",
    "DetectionSuppressor",
    "DetectionEngine",
    "EventWindow",
    # rules
    "generate_rule_detection_id",
    "RapidProcessSpawnRule",
    "ShortLivedProcessStormRule",
    "MetricSpikeRule",
    "ConnectionSurgeRule",
    "ThresholdFlappingRule",
    "PressureCombinationRule",
    # suppression
    "AlertStormSuppressor",
]
