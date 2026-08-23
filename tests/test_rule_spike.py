"""Tests for MetricSpikeRule (spike.v1).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.detection.contracts import Confidence, Severity
from cortex_v1.core.detection.rules.spike import MetricSpikeRule
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.metric_series import MetricSample, MetricSeriesBuffer


def test_rule_spike_triggers_on_z_score_excursion() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer(max_samples_per_key=100)
    rule = MetricSpikeRule(metric_key="system.cpu.percent", z_threshold=3.0, min_samples=10)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # 15 samples around 20%
    for i in range(15):
        sample = MetricSample(
            observation_id=f"obs-{i}",
            monotonic_ts=1000.0 + i,
            occurred_at_utc=now,
            value=20.0 + (i % 2),  # 20.0 or 21.0 -> std ~= 0.5
        )
        series.append("system.cpu.percent", sample)

    # Spike sample: 95.0%
    spike_sample = MetricSample(
        observation_id="obs-spike",
        monotonic_ts=1016.0,
        occurred_at_utc=now,
        value=95.0,
    )
    series.append("system.cpu.percent", spike_sample)

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 1
    det = detections[0]
    assert det.rule_id == "spike.v1"
    assert det.severity == Severity.HIGH  # value > 90
    assert det.confidence == Confidence.MEDIUM  # < 30 samples
    assert det.scope_key == "metric:system.cpu.percent"
    assert len(det.evidence) >= 1
    assert len(det.limitations) >= 1


def test_rule_spike_requires_min_samples_for_baseline() -> None:
    clock = ManualClock(start_monotonic=1000.0)
    window = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series = MetricSeriesBuffer(max_samples_per_key=100)
    rule = MetricSpikeRule(metric_key="system.cpu.percent", z_threshold=3.0, min_samples=10)

    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # Only 3 samples -> insufficient baseline
    for i in range(3):
        series.append(
            "system.cpu.percent",
            MetricSample(
                observation_id=f"obs-{i}",
                monotonic_ts=1000.0 + i,
                occurred_at_utc=now,
                value=20.0,
            ),
        )

    detections = rule.evaluate(window, series, now)
    assert len(detections) == 0
