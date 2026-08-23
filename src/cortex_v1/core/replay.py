"""Deterministic replay engine executing recorded observation scenarios through pipeline and detectors.
"""
from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass
from typing import Any

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.detection.contracts import Detection
from cortex_v1.core.detection.engine import DetectionEngine
from cortex_v1.core.detection.rules import (
    ConnectionSurgeRule,
    MetricSpikeRule,
    PressureCombinationRule,
    RapidProcessSpawnRule,
    ShortLivedProcessStormRule,
    ThresholdFlappingRule,
)
from cortex_v1.core.detection.suppression import AlertStormSuppressor
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.events.bus import EventBus
from cortex_v1.core.events.envelope import Event
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.events.metric_series import MetricSeriesBuffer
from cortex_v1.core.events.pipeline import EventPromotionPipeline
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.snapshots import (
    ConnectionInfo,
    CpuSnapshot,
    DiskSnapshot,
    DiskVolumeCounters,
    MemorySnapshot,
    NetworkSnapshot,
    NicCounters,
    ProcessEntry,
    ProcessSnapshot,
)

__all__ = [
    "ReplayScenario",
    "ReplayResult",
    "ReplayEngine",
    "load_scenario",
]


@dataclass(frozen=True, slots=True)
class ReplayScenario:
    scenario_name: str
    description: str
    observations: tuple[ObservationResult[Any], ...]


@dataclass(frozen=True, slots=True)
class ReplayResult:
    scenario_name: str
    events: tuple[Event[Any], ...]
    detections: tuple[Detection, ...]

    def canonical_output(self) -> str:
        """Return canonical JSON representation of replay events and detections."""
        payload: dict[str, Any] = {
            "scenario": self.scenario_name,
            "events": [json.loads(canonical_json(e)) for e in self.events],
            "detections": [
                {
                    "detection_id": d.detection_id,
                    "rule_id": d.rule_id,
                    "rule_version": d.rule_version,
                    "scope_key": d.scope_key,
                    "detected_at_utc": d.detected_at_utc.isoformat(),
                    "severity": d.severity.value,
                    "confidence": d.confidence.value,
                    "summary": d.summary,
                    "evidence": [{"kind": e.kind.value, "identifier": e.identifier} for e in d.evidence],
                    "limitations": list(d.limitations),
                    "recurrence_count": d.recurrence_count,
                }
                for d in self.detections
            ],
        }
        return json.dumps(payload, indent=2, sort_keys=True)


def _parse_observation_data(observer_id: str, raw: dict[str, Any]) -> Any:
    if observer_id == "cpu":
        return CpuSnapshot(
            percent=raw.get("percent"),
            core_count=raw.get("core_count"),
            per_core_percent=tuple(raw.get("per_core_percent", ())),
        )
    elif observer_id == "memory":
        return MemorySnapshot(
            total_bytes=raw.get("total_bytes"),
            available_bytes=raw.get("available_bytes"),
            used_bytes=raw.get("used_bytes"),
            percent=raw.get("percent"),
            commit_total_bytes=raw.get("commit_total_bytes"),
            commit_limit_bytes=raw.get("commit_limit_bytes"),
            pressure_percent=raw.get("pressure_percent"),
        )
    elif observer_id == "process":
        procs = [
            ProcessEntry(
                pid=p["pid"],
                create_time_epoch=p.get("create_time_epoch"),
                name=p.get("name"),
                ppid=p.get("ppid"),
                cpu_percent=p.get("cpu_percent"),
                memory_bytes=p.get("memory_bytes", p.get("memory_rss_bytes")),
                status=p.get("status"),
                username=p.get("username"),
            )
            for p in raw.get("processes", [])
        ]
        return ProcessSnapshot(
            processes=tuple(procs),
            total_process_count=raw.get("total_process_count", len(procs)),
            was_truncated=raw.get("was_truncated", False),
        )
    elif observer_id == "network":
        nics = [
            NicCounters(
                nic_name=n["nic_name"],
                bytes_sent=n.get("bytes_sent"),
                bytes_received=n.get("bytes_received"),
                packets_sent=n.get("packets_sent"),
                packets_received=n.get("packets_received"),
            )
            for n in raw.get("nic_counters", [])
        ]
        conns = [
            ConnectionInfo(
                family=c.get("family"),
                conn_type=c.get("conn_type"),
                local_addr=c.get("local_addr"),
                remote_addr=c.get("remote_addr"),
                status=c.get("status"),
                pid=c.get("pid"),
            )
            for c in raw.get("connections", [])
        ]
        return NetworkSnapshot(
            nic_counters=tuple(nics),
            connections=tuple(conns),
            connection_count=raw.get("connection_count", len(conns)),
        )
    elif observer_id == "disk":
        vols = [
            DiskVolumeCounters(
                device=v["device"],
                read_bytes=v.get("read_bytes"),
                write_bytes=v.get("write_bytes"),
                read_count=v.get("read_count"),
                write_count=v.get("write_count"),
            )
            for v in raw.get("volumes", [])
        ]
        return DiskSnapshot(volumes=tuple(vols))
    return raw


def load_scenario(path: pathlib.Path | str) -> ReplayScenario:
    """Load a replay scenario fixture from JSON file."""
    p = pathlib.Path(path)
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    obs_list: list[ObservationResult[Any]] = []
    for raw in data.get("observations", []):
        obs_id = raw["observation_id"]
        observer_id = raw["observer_id"]
        parsed_data = _parse_observation_data(observer_id, raw.get("data", {}))
        status_str = raw.get("status", "SUCCESS").upper()
        status_enum = (
            ObservationStatus[status_str]
            if status_str in ObservationStatus.__members__
            else ObservationStatus.SUCCESS
        )

        obs = ObservationResult(
            observation_id=obs_id,
            observer_id=observer_id,
            observer_version=raw.get("observer_version", "1.0.0"),
            sequence=raw.get("sequence", 1),
            observed_at_utc=raw.get("observed_at_utc", "2026-08-23T12:00:00+00:00"),
            monotonic_ts=raw.get("monotonic_ts", 1000.0),
            duration_ms=raw.get("duration_ms", 1.0),
            status=status_enum,
            data=parsed_data,
            quality=ObservationQuality(completeness=1.0),
            capability_status=CapabilityStatus.SUPPORTED,
            mechanism=f"replay.{observer_id}",
        )
        obs_list.append(obs)

    return ReplayScenario(
        scenario_name=data.get("scenario_name", p.stem),
        description=data.get("description", ""),
        observations=tuple(obs_list),
    )


class ReplayEngine:
    """Deterministic replay execution engine."""

    def __init__(self) -> None:
        self._clock = ManualClock(start_monotonic=1000.0)
        self._id_gen = SequentialIdGenerator()
        self._bus = EventBus(clock=self._clock)
        self._series = MetricSeriesBuffer(max_samples_per_key=100)
        self._pipeline = EventPromotionPipeline(
            bus=self._bus,
            id_generator=self._id_gen,
            series_buffer=self._series,
        )
        self._window = EventWindow(clock=self._clock, max_events=1000, max_age_seconds=3600.0)
        self._detectors = (
            RapidProcessSpawnRule(),
            ShortLivedProcessStormRule(),
            MetricSpikeRule(),
            ConnectionSurgeRule(),
            ThresholdFlappingRule(),
            PressureCombinationRule(),
        )
        self._suppressor = AlertStormSuppressor(cooldown_seconds=60.0)
        self._engine = DetectionEngine(
            detectors=self._detectors,
            window=self._window,
            series=self._series,
            clock=self._clock,
            id_generator=self._id_gen,
            suppressor=self._suppressor,
        )

    def run(
        self,
        scenario: ReplayScenario,
        *,
        detection_sink: Any | None = None,
    ) -> ReplayResult:
        """Run scenario through promotion pipeline and detection engine deterministically."""
        all_events: list[Event[Any]] = []
        all_detections: list[Detection] = []

        for obs in scenario.observations:
            events = self._pipeline.promote_only(obs)
            for evt in events:
                all_events.append(evt)
                dets = self._engine.handle_event(evt)
                all_detections.extend(dets)
                if detection_sink is not None:
                    for d in dets:
                        try:
                            detection_sink.handle_detection(d)
                        except Exception:
                            pass

        return ReplayResult(
            scenario_name=scenario.scenario_name,
            events=tuple(all_events),
            detections=tuple(all_detections),
        )
