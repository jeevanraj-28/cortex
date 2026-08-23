"""Tests executing all 6 golden scenarios and verifying bit-for-bit replay determinism.
"""
from __future__ import annotations

import pathlib

import pytest

from cortex_v1.core.replay import ReplayEngine, load_scenario


@pytest.mark.parametrize(
    "scenario_name,expected_rule_id",
    [
        ("rapid_spawn", "rapid_spawn.v1"),
        ("short_lived", "short_lived.v1"),
        ("cpu_spike", "spike.v1"),
        ("conn_surge", "conn_surge.v1"),
        ("flapping", "flapping.v1"),
        ("pressure_comb", "pressure_comb.v1"),
    ],
)
def test_golden_scenario_triggers_expected_detection(
    scenario_name: str,
    expected_rule_id: str,
) -> None:
    scenario_path = pathlib.Path(__file__).parent / "golden" / f"{scenario_name}.json"
    assert scenario_path.exists(), f"Scenario fixture {scenario_path} not found!"

    scenario = load_scenario(scenario_path)
    engine = ReplayEngine()
    result = engine.run(scenario)

    assert len(result.detections) >= 1, f"Scenario {scenario_name} emitted 0 detections!"
    rule_ids = [d.rule_id for d in result.detections]
    assert expected_rule_id in rule_ids


def test_replay_is_strictly_deterministic_across_runs() -> None:
    scenario_path = pathlib.Path(__file__).parent / "golden" / "rapid_spawn.json"
    scenario = load_scenario(scenario_path)

    engine1 = ReplayEngine()
    result1 = engine1.run(scenario)

    engine2 = ReplayEngine()
    result2 = engine2.run(scenario)

    assert result1.canonical_output() == result2.canonical_output()
