"""Automated lint test enforcing language discipline across all detection code and rules.

Per ADR-015, Cortex outputs descriptive, factual telemetry and never uses ungrounded,
alarmist vocabulary such as 'malicious', 'threat', 'attack', 'compromised', 'bad actor',
'hacker', or 'suspicious'.
"""
from __future__ import annotations

import ast
import pathlib
import re
from datetime import UTC, datetime

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.rules.conn_surge import ConnectionSurgeRule
from cortex_v1.core.detection.rules.flapping import ThresholdFlappingRule
from cortex_v1.core.detection.rules.pressure_comb import PressureCombinationRule
from cortex_v1.core.detection.rules.rapid_spawn import RapidProcessSpawnRule
from cortex_v1.core.detection.rules.short_lived import ShortLivedProcessStormRule
from cortex_v1.core.detection.rules.spike import MetricSpikeRule
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.metric_series import MetricSample, MetricSeriesBuffer
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    MemoryPressureChangedPayload,
    NetworkConnectionOpenedPayload,
    ProcessExitedPayload,
    ProcessStartedPayload,
)

FORBIDDEN_TERMS = frozenset([
    "malicious",
    "malware",
    "threat",
    "attack",
    "attacker",
    "compromise",
    "compromised",
    "bad actor",
    "hacker",
    "suspicious",
])


def _check_text_for_forbidden_terms(text: str) -> list[str]:
    violations: list[str] = []
    text_lower = text.lower()
    for term in FORBIDDEN_TERMS:
        # Use regex word boundary to match exact words/phrases
        pattern = r"\b" + re.escape(term) + r"\b"
        if re.search(pattern, text_lower):
            violations.append(term)
    return violations


def test_lint_no_forbidden_language_in_detection_sources() -> None:
    """Scan all source files under core/detection/ for forbidden alarmist vocabulary."""
    detection_dir = pathlib.Path(__file__).parent.parent / "src" / "cortex_v1" / "core" / "detection"
    assert detection_dir.exists() and detection_dir.is_dir()

    source_files = list(detection_dir.rglob("*.py"))
    assert len(source_files) > 0, "No detection source files found!"

    all_violations: list[str] = []

    for src_path in source_files:
        content = src_path.read_text(encoding="utf-8")

        # 1. Full text scan (comments, docstrings, code)
        text_violations = _check_text_for_forbidden_terms(content)
        for term in text_violations:
            all_violations.append(f"{src_path.name}: contains forbidden term '{term}' in source text")

        # 2. AST string constant scan
        tree = ast.parse(content, filename=str(src_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                str_violations = _check_text_for_forbidden_terms(node.value)
                for term in str_violations:
                    all_violations.append(
                        f"{src_path.name}:{node.lineno}: string literal contains forbidden term '{term}'"
                    )

    assert not all_violations, "Found language discipline violations:\n" + "\n".join(all_violations)


def test_lint_emitted_detections_conform_to_language_discipline() -> None:
    """Verify that all 6 detectors emit summaries and limitations free of forbidden vocabulary."""
    clock = ManualClock(start_monotonic=1000.0)
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    # 1. RapidProcessSpawnRule
    window1 = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series1 = MetricSeriesBuffer()
    for i in range(5):
        window1.add(
            Event(
                event_id=f"evt-r-{i}",
                event_type=EventType.PROCESS_STARTED,
                schema_version=1,
                lane=EventLane.CRITICAL,
                occurred_at_utc=now,
                observed_at_utc=now,
                monotonic_ts=1000.0 + i,
                source_observation_ids=("obs-1",),
                actor=ActorRef(RefKind.PROCESS, "proc:app.exe", "app.exe"),
                resource=None,
                payload=ProcessStartedPayload("app.exe", 1000, 1000.0, None, "u", 1, None),
                quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
                coalesced_count=0,
            )
        )
    r1_dets = RapidProcessSpawnRule(5, 10.0).evaluate(window1, series1, now)

    # 2. ShortLivedProcessStormRule
    window2 = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series2 = MetricSeriesBuffer()
    for i in range(5):
        window2.add(
            Event(
                event_id=f"evt-s-{i}",
                event_type=EventType.PROCESS_EXITED,
                schema_version=1,
                lane=EventLane.CRITICAL,
                occurred_at_utc=now,
                observed_at_utc=now,
                monotonic_ts=1000.0 + i,
                source_observation_ids=("obs-1",),
                actor=ActorRef(RefKind.PROCESS, "proc:app.exe", "app.exe"),
                resource=None,
                payload=ProcessExitedPayload("app.exe", 1000, 1000.0, None, "NOT_OBSERVABLE", 0.5),
                quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
                coalesced_count=0,
            )
        )
    r2_dets = ShortLivedProcessStormRule(5, 2.0, 10.0).evaluate(window2, series2, now)

    # 3. MetricSpikeRule
    window3 = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series3 = MetricSeriesBuffer()
    for i in range(15):
        series3.append("system.cpu.percent", MetricSample(f"obs-{i}", 1000.0 + i, now, 20.0))
    series3.append("system.cpu.percent", MetricSample("obs-spk", 1016.0, now, 95.0))
    r3_dets = MetricSpikeRule("system.cpu.percent", 3.0, 10).evaluate(window3, series3, now)

    # 4. ConnectionSurgeRule
    window4 = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series4 = MetricSeriesBuffer()
    for i in range(10):
        window4.add(
            Event(
                event_id=f"evt-c-{i}",
                event_type=EventType.NETWORK_CONNECTION_OPENED,
                schema_version=1,
                lane=EventLane.CRITICAL,
                occurred_at_utc=now,
                observed_at_utc=now,
                monotonic_ts=1000.0 + (i * 0.2),
                source_observation_ids=("obs-1",),
                actor=ActorRef(RefKind.PROCESS, "pid:123", "app.exe"),
                resource=None,
                payload=NetworkConnectionOpenedPayload(
                    "AF_INET", "SOCK_STREAM", "127.0.0.1:5000", "127.0.0.1:80", 123, 1000.0, "app.exe", True
                ),
                quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
                coalesced_count=0,
            )
        )
    r4_dets = ConnectionSurgeRule(10, 5.0).evaluate(window4, series4, now)

    # 5. ThresholdFlappingRule
    window5 = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series5 = MetricSeriesBuffer()
    for i, d in enumerate(["ENTERED", "EXITED", "ENTERED", "EXITED"]):
        window5.add(
            Event(
                event_id=f"evt-f-{i}",
                event_type=EventType.CPU_THRESHOLD_CROSSED,
                schema_version=1,
                lane=EventLane.METRIC,
                occurred_at_utc=now,
                observed_at_utc=now,
                monotonic_ts=1000.0 + i,
                source_observation_ids=("obs-1",),
                actor=ActorRef(RefKind.SYSTEM, "system:cpu", "CPU"),
                resource=None,
                payload=CpuThresholdCrossedPayload(d, 85.0, 90.0, 2),
                quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
                coalesced_count=0,
            )
        )
    r5_dets = ThresholdFlappingRule(4, 30.0).evaluate(window5, series5, now)

    # 6. PressureCombinationRule
    window6 = EventWindow(clock=clock, max_events=100, max_age_seconds=60.0)
    series6 = MetricSeriesBuffer()
    window6.add(
        Event(
            event_id="evt-p-cpu",
            event_type=EventType.CPU_THRESHOLD_CROSSED,
            schema_version=1,
            lane=EventLane.METRIC,
            occurred_at_utc=now,
            observed_at_utc=now,
            monotonic_ts=1000.0,
            source_observation_ids=("obs-1",),
            actor=ActorRef(RefKind.SYSTEM, "system:cpu", "CPU"),
            resource=None,
            payload=CpuThresholdCrossedPayload("ENTERED", 85.0, 92.0, 2),
            quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
            coalesced_count=0,
        )
    )
    window6.add(
        Event(
            event_id="evt-p-mem",
            event_type=EventType.MEMORY_PRESSURE_CHANGED,
            schema_version=1,
            lane=EventLane.METRIC,
            occurred_at_utc=now,
            observed_at_utc=now,
            monotonic_ts=1001.0,
            source_observation_ids=("obs-2",),
            actor=ActorRef(RefKind.SYSTEM, "system:memory", "Memory"),
            resource=None,
            payload=MemoryPressureChangedPayload("NORMAL", "HIGH", 500_000, 8_000_000, 6.25),
            quality=EventQuality(Completeness.COMPLETE, ObservationStatus.SUCCESS, 1.0, ()),
            coalesced_count=0,
        )
    )
    r6_dets = PressureCombinationRule(15.0).evaluate(window6, series6, now)

    all_emitted = [*r1_dets, *r2_dets, *r3_dets, *r4_dets, *r5_dets, *r6_dets]
    assert len(all_emitted) == 6, f"Expected 6 detections, got {len(all_emitted)}"

    violations: list[str] = []
    for d in all_emitted:
        # Check summary
        for term in _check_text_for_forbidden_terms(d.summary):
            violations.append(f"Rule {d.rule_id} summary contains forbidden term '{term}': {d.summary}")
        # Check limitations
        for lim in d.limitations:
            for term in _check_text_for_forbidden_terms(lim):
                violations.append(f"Rule {d.rule_id} limitation contains forbidden term '{term}': {lim}")

    assert not violations, "Emitted detections contained language violations:\n" + "\n".join(violations)
