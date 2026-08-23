import json
import typing

from cortex_v1.core.contracts import (
    CapabilityStatus,
    DetectedEvent,
    Episode,
    Event,
    HealthStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)


def test_event_immutability_and_serialization():
    event = Event(
        source="cpu",
        type="SPIKE_DETECTED",
        severity="HIGH",
        metadata={"percent": 98.4},
    )

    assert event.source == "cpu"
    assert event.severity == "HIGH"
    assert event.metadata["percent"] == 98.4

    # Serialization
    d = event.to_dict()
    assert d["source"] == "cpu"
    assert d["type"] == "SPIKE_DETECTED"
    assert d["severity"] == "HIGH"
    assert d["metadata"] == {"percent": 98.4}

    j = event.to_json()
    assert json.loads(j) == d

    # Deserialization
    recreated = Event.from_dict(d)
    assert recreated == event


def test_detected_event_subclass():
    event = DetectedEvent(
        source="memory",
        type="LEAK_SUSPECTED",
        severity="MEDIUM",
        detection_engine="RuleEngineV1",
        detection_rule="RULE_MEM_01",
        previous_state={"mb": 1024},
    )

    d = event.to_dict()
    assert d["detection_engine"] == "RuleEngineV1"
    assert d["detection_rule"] == "RULE_MEM_01"
    assert d["previous_state"] == {"mb": 1024}


def test_episode_lifecycle_and_immutability():
    start = Event(source="cpu", type="BREACH_START", timestamp="2026-01-01T00:00:00+00:00")
    mid = Event(source="cpu", type="BREACH_PEAK", timestamp="2026-01-01T00:01:00+00:00")
    end = Event(source="cpu", type="BREACH_END", timestamp="2026-01-01T00:02:30+00:00")

    ep0 = Episode(source="cpu", start_event=start)
    assert ep0.duration_seconds == 0.0
    assert len(ep0.events) == 0

    # Add event produces new immutable episode
    ep1 = ep0.add_event(mid)
    assert len(ep0.events) == 0
    assert len(ep1.events) == 1
    assert ep1.events[0] == mid

    # Close episode calculates duration
    ep2 = ep1.close(end)
    assert ep2.end_event == end
    assert len(ep2.events) == 2
    assert ep2.duration_seconds == 150.0  # 2 minutes 30 seconds


def test_observation_result():
    res_ok = ObservationResult(
        observation_id="obs-001",
        observer_id="cpu",
        observer_version="1.0.0",
        sequence=1,
        observed_at_utc="2026-01-01T00:00:00+00:00",
        monotonic_ts=100.0,
        duration_ms=1.2,
        status=ObservationStatus.SUCCESS,
        data={"cpu": 45.0},
        quality=ObservationQuality(completeness=1.0),
        capability_status=CapabilityStatus.SUPPORTED,
        mechanism="psutil.cpu_percent",
    )
    assert res_ok.is_valid()
    assert res_ok.success is True
    assert res_ok.data == {"cpu": 45.0}
    assert res_ok.error_code is None

    res_fail = ObservationResult(
        observation_id="obs-002",
        observer_id="cpu",
        observer_version="1.0.0",
        sequence=2,
        observed_at_utc="2026-01-01T00:00:01+00:00",
        monotonic_ts=101.0,
        duration_ms=5.0,
        status=ObservationStatus.FAILED,
        data=None,
        quality=ObservationQuality(completeness=0.0, notes="Device unreachable"),
        capability_status=CapabilityStatus.FAILED,
        mechanism="psutil.cpu_percent",
        error_code="DEVICE_UNREACHABLE",
        error_detail="Device unreachable",
    )
    assert not res_fail.is_valid()
    assert res_fail.success is False
    assert res_fail.data is None
    assert res_fail.error_code == "DEVICE_UNREACHABLE"
    assert res_fail.error_detail == "Device unreachable"


def test_health_status_type_hints():
    # Verify no NameError on evaluating type hints (e.g. bool vs boolean)
    hints = typing.get_type_hints(HealthStatus)
    assert hints["healthy"] is bool
    assert hints["module_name"] is str

    status = HealthStatus(module_name="cpu_observer", healthy=True)
    assert status.healthy is True
