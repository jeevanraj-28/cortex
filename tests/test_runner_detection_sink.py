"""Tests for the Phase 2 runner detection sink extension point."""
from __future__ import annotations

import pathlib

from cortex_v1.core.detection.contracts import (
    Detection,
)
from cortex_v1.core.replay import ReplayEngine, load_scenario


class RecordingDetectionSink:
    """Mock detection sink recording handled detections."""

    def __init__(self) -> None:
        self.detections: list[Detection] = []

    def handle_detection(self, detection: Detection) -> None:
        self.detections.append(detection)


class FailingDetectionSink:
    """Mock detection sink that raises on every call."""

    def __init__(self) -> None:
        self.calls = 0

    def handle_detection(self, detection: Detection) -> None:
        self.calls += 1
        raise RuntimeError("Simulated sink crash")


def test_runner_without_detection_sink_behaves_identically() -> None:
    scenario_path = pathlib.Path(__file__).parent / "golden" / "rapid_spawn.json"
    scenario = load_scenario(scenario_path)

    engine1 = ReplayEngine()
    res1 = engine1.run(scenario)

    engine2 = ReplayEngine()
    res2 = engine2.run(scenario, detection_sink=None)

    assert res1.scenario_name == res2.scenario_name
    assert len(res1.events) == len(res2.events)
    assert len(res1.detections) == len(res2.detections)
    assert [d.detection_id for d in res1.detections] == [d.detection_id for d in res2.detections]


def test_detection_sink_exception_does_not_affect_detection_output() -> None:
    scenario_path = pathlib.Path(__file__).parent / "golden" / "rapid_spawn.json"
    scenario = load_scenario(scenario_path)

    failing_sink = FailingDetectionSink()
    engine = ReplayEngine()
    res = engine.run(scenario, detection_sink=failing_sink)

    assert len(res.detections) > 0
    assert failing_sink.calls == len(res.detections)
