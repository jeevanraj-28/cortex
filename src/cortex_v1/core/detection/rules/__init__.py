"""The Six Detectors package.

Transparent, deterministic detection rules with evidence links, ordinal confidence,
and explicit stated limitations.
"""
from __future__ import annotations

from cortex_v1.core.detection.rules.base import generate_rule_detection_id
from cortex_v1.core.detection.rules.conn_surge import ConnectionSurgeRule
from cortex_v1.core.detection.rules.flapping import ThresholdFlappingRule
from cortex_v1.core.detection.rules.pressure_comb import PressureCombinationRule
from cortex_v1.core.detection.rules.rapid_spawn import RapidProcessSpawnRule
from cortex_v1.core.detection.rules.short_lived import ShortLivedProcessStormRule
from cortex_v1.core.detection.rules.spike import MetricSpikeRule

__all__ = [
    "generate_rule_detection_id",
    "RapidProcessSpawnRule",
    "ShortLivedProcessStormRule",
    "MetricSpikeRule",
    "ConnectionSurgeRule",
    "ThresholdFlappingRule",
    "PressureCombinationRule",
]
