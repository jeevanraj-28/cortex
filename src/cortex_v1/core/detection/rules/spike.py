"""Metric Spike detection rule (spike.v1).

Detects statistical z-score excursions exceeding baseline standard deviations in metric series.
"""
from __future__ import annotations

import math
from datetime import datetime

from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.detection.rules.base import generate_rule_detection_id
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.metric_series import MetricSeriesBuffer

__all__ = ["MetricSpikeRule"]


class MetricSpikeRule:
    """Detects statistical spikes above baseline standard deviations."""

    rule_id: str = "spike.v1"
    rule_version: str = "1.0.0"

    def __init__(
        self,
        metric_key: str = "system.cpu.percent",
        z_threshold: float = 3.0,
        min_samples: int = 10,
    ) -> None:
        if z_threshold <= 0.0:
            raise ValueError(f"z_threshold must be > 0.0, got {z_threshold}")
        if min_samples < 3:
            raise ValueError(f"min_samples must be >= 3, got {min_samples}")
        self._metric_key: str = metric_key
        self._z_threshold: float = z_threshold
        self._min_samples: int = min_samples

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        samples = series.recent(self._metric_key, limit=60)
        if len(samples) < self._min_samples:
            return ()

        baseline_samples = samples[:-1]
        target = samples[-1]

        values = [s.value for s in baseline_samples]
        n = len(values)
        mean = sum(values) / n
        variance = sum((x - mean) ** 2 for x in values) / n
        std = math.sqrt(variance)

        if std < 0.001:
            std = 0.001

        z_score = (target.value - mean) / std
        if z_score < self._z_threshold:
            return ()

        evidence = (EvidenceRef(EvidenceKind.OBSERVATION, target.observation_id),)
        evidence_ids = (target.observation_id,)
        scope_key = f"metric:{self._metric_key}"
        det_id = generate_rule_detection_id(self.rule_id, scope_key, now_utc, evidence_ids)

        severity = Severity.HIGH if target.value > 90.0 else Severity.MEDIUM
        confidence = Confidence.HIGH if len(samples) >= 30 else Confidence.MEDIUM

        summary = (
            f"Metric spike on '{self._metric_key}': value {target.value:.1f} "
            f"exceeds baseline mean {mean:.1f} (+{z_score:.1f} std dev)."
        )

        limitations = (
            "Baseline computed over recent buffer samples only.",
            "Does not account for diurnal or scheduled workload patterns.",
        )

        det = Detection(
            detection_id=det_id,
            rule_id=self.rule_id,
            rule_version=self.rule_version,
            scope_key=scope_key,
            detected_at_utc=now_utc,
            window_start_utc=target.occurred_at_utc,
            window_end_utc=target.occurred_at_utc,
            severity=severity,
            confidence=confidence,
            summary=summary,
            evidence=evidence,
            evidence_truncated=False,
            limitations=limitations,
            recurrence_count=1,
            first_seen_utc=target.occurred_at_utc,
            last_seen_utc=target.occurred_at_utc,
        )

        return (det,)
