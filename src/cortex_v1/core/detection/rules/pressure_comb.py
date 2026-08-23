"""Pressure Combination detection rule (pressure_comb.v1).

Correlates concurrent excursions across multiple system domains (e.g. CPU excursion + Memory pressure).
"""
from __future__ import annotations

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
from cortex_v1.core.events.envelope import EventType
from cortex_v1.core.events.metric_series import MetricSeriesBuffer
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    MemoryPressureChangedPayload,
)

__all__ = ["PressureCombinationRule"]


class PressureCombinationRule:
    """Detects correlated multi-domain pressure across CPU and Memory."""

    rule_id: str = "pressure_comb.v1"
    rule_version: str = "1.0.0"

    def __init__(self, window_seconds: float = 15.0) -> None:
        if window_seconds <= 0.0:
            raise ValueError(f"window_seconds must be > 0.0, got {window_seconds}")
        self._window_seconds: float = window_seconds

    def evaluate(
        self,
        window: EventWindow,
        series: MetricSeriesBuffer,
        now_utc: datetime,
    ) -> tuple[Detection, ...]:
        all_events = window.events()
        if not all_events:
            return ()

        latest_mono = all_events[-1].monotonic_ts
        cutoff_mono = latest_mono - self._window_seconds

        cpu_entered = [
            e
            for e in window.of_type(EventType.CPU_THRESHOLD_CROSSED)
            if e.monotonic_ts >= cutoff_mono
            and isinstance(e.payload, CpuThresholdCrossedPayload)
            and e.payload.direction == "ENTERED"
        ]

        mem_pressured = [
            e
            for e in window.of_type(EventType.MEMORY_PRESSURE_CHANGED)
            if e.monotonic_ts >= cutoff_mono
            and isinstance(e.payload, MemoryPressureChangedPayload)
            and e.payload.new_level != "NORMAL"
        ]

        if not cpu_entered or not mem_pressured:
            return ()

        latest_cpu = cpu_entered[-1]
        latest_mem = mem_pressured[-1]

        evidence = (
            EvidenceRef(EvidenceKind.EVENT, latest_cpu.event_id),
            EvidenceRef(EvidenceKind.EVENT, latest_mem.event_id),
        )
        evidence_ids = (latest_cpu.event_id, latest_mem.event_id)
        scope_key = "system:multi_domain_pressure"
        det_id = generate_rule_detection_id(self.rule_id, scope_key, now_utc, evidence_ids)

        window_start = min(latest_cpu.occurred_at_utc, latest_mem.occurred_at_utc)
        window_end = max(latest_cpu.occurred_at_utc, latest_mem.occurred_at_utc)

        summary = "Combined resource pressure: concurrent CPU threshold excursion and elevated Memory pressure."

        limitations = (
            "Correlates simultaneous domain pressures; does not establish "
            "causal direction between CPU and memory pressure.",
        )

        det = Detection(
            detection_id=det_id,
            rule_id=self.rule_id,
            rule_version=self.rule_version,
            scope_key=scope_key,
            detected_at_utc=now_utc,
            window_start_utc=window_start,
            window_end_utc=window_end,
            severity=Severity.HIGH,
            confidence=Confidence.HIGH,
            summary=summary,
            evidence=evidence,
            evidence_truncated=False,
            limitations=limitations,
            recurrence_count=1,
            first_seen_utc=window_start,
            last_seen_utc=window_end,
        )

        return (det,)
