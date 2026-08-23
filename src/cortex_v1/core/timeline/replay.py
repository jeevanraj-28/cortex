"""Deterministic stored evidence replay harness (§F.13).

Executes historical observation events from SQLite storage through detection and episode
engines with strict bit-for-bit determinism, zero live system calls, zero EventBus invocations,
and zero writable database connections.
"""
from __future__ import annotations

import contextlib
import json
import pathlib
import sqlite3
from collections.abc import Generator
from datetime import datetime
from typing import Any

from cortex_v1.core.configuration import EpisodeConfig
from cortex_v1.core.contracts import ObservationStatus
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
from cortex_v1.core.episodes.contracts import Episode
from cortex_v1.core.episodes.engine import EpisodeEngine
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
    ResourceRef,
)
from cortex_v1.core.events.metric_series import MetricSeriesBuffer
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    DiskActivityChangedPayload,
    MemoryPressureChangedPayload,
    NetworkConnectionClosedPayload,
    NetworkConnectionOpenedPayload,
    ProcessExitedPayload,
    ProcessStartedPayload,
)
from cortex_v1.core.events.serialization import canonical_json, fingerprint
from cortex_v1.core.storage.timeformat import format_utc, parse_utc
from cortex_v1.core.timeline.contracts import RetentionCoverage
from cortex_v1.core.timeline.replay_contracts import (
    ReplayRequest,
    ReplayResult,
    SchemaDriftError,
)

__all__ = ["StoredEvidenceReplayEngine"]

CURRENT_SCHEMA_VERSION = 1


def _deserialize_payload(event_type: EventType, payload_dict: dict[str, Any]) -> Any:
    """Reconstruct typed payload dataclass from dictionary."""
    if event_type == EventType.PROCESS_STARTED:
        return ProcessStartedPayload(**payload_dict)
    elif event_type == EventType.PROCESS_EXITED:
        return ProcessExitedPayload(**payload_dict)
    elif event_type == EventType.NETWORK_CONNECTION_OPENED:
        return NetworkConnectionOpenedPayload(**payload_dict)
    elif event_type == EventType.NETWORK_CONNECTION_CLOSED:
        return NetworkConnectionClosedPayload(**payload_dict)
    elif event_type == EventType.CPU_THRESHOLD_CROSSED:
        return CpuThresholdCrossedPayload(**payload_dict)
    elif event_type == EventType.MEMORY_PRESSURE_CHANGED:
        return MemoryPressureChangedPayload(**payload_dict)
    elif event_type == EventType.DISK_ACTIVITY_CHANGED:
        return DiskActivityChangedPayload(**payload_dict)
    else:
        raise ValueError(f"Unknown EventType: {event_type}")


class StoredEvidenceReplayEngine:
    """Offline deterministic replay engine operating over SQLite database files."""

    def __init__(
        self,
        db_path: pathlib.Path | str,
        episode_config: EpisodeConfig | None = None,
    ) -> None:
        self._db_path = pathlib.Path(db_path)
        self._episode_config = episode_config or EpisodeConfig()

    @contextlib.contextmanager
    def _acquire_read_conn(self) -> Generator[sqlite3.Connection, None, None]:
        """Open a guaranteed read-only connection."""
        uri = f"file:{self._db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, isolation_level=None)
        conn.execute("PRAGMA query_only = ON;")
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
        finally:
            conn.close()

    def _get_coverage(
        self,
        requested_from_utc: datetime,
        requested_to_utc: datetime,
    ) -> RetentionCoverage:
        query = "SELECT MIN(occurred_at_utc), MAX(occurred_at_utc) FROM events;"
        with self._acquire_read_conn() as conn:
            row = conn.execute(query).fetchone()

        earliest_utc: datetime | None = None
        latest_utc: datetime | None = None

        if row and row[0] is not None:
            earliest_utc = parse_utc(row[0])
        if row and row[1] is not None:
            latest_utc = parse_utc(row[1])

        if earliest_utc is None:
            return RetentionCoverage(
                earliest_retained_utc=None,
                latest_retained_utc=None,
                requested_from_utc=requested_from_utc,
                requested_to_utc=requested_to_utc,
                fully_covered=False,
                uncovered_reason="no retained records exist in database",
            )

        if requested_from_utc < earliest_utc:
            diff_sec = int((earliest_utc - requested_from_utc).total_seconds())
            return RetentionCoverage(
                earliest_retained_utc=earliest_utc,
                latest_retained_utc=latest_utc,
                requested_from_utc=requested_from_utc,
                requested_to_utc=requested_to_utc,
                fully_covered=False,
                uncovered_reason=(
                    f"requested range starts {diff_sec}s before the earliest retained record ({format_utc(earliest_utc)})"
                ),
            )

        return RetentionCoverage(
            earliest_retained_utc=earliest_utc,
            latest_retained_utc=latest_utc,
            requested_from_utc=requested_from_utc,
            requested_to_utc=requested_to_utc,
            fully_covered=True,
            uncovered_reason=None,
        )

    def replay(self, request: ReplayRequest) -> ReplayResult:
        """Execute deterministic replay over stored evidence in request range."""
        coverage = self._get_coverage(request.from_utc, request.to_utc)

        from_str = format_utc(request.from_utc)
        to_str = format_utc(request.to_utc)

        # 1. Fetch stored detection IDs in the requested window
        stored_detection_ids: set[str] = set()
        with self._acquire_read_conn() as conn:
            det_rows = conn.execute(
                "SELECT detection_id FROM detections WHERE detected_at_utc >= ? AND detected_at_utc <= ?;",
                (from_str, to_str),
            ).fetchall()
            stored_detection_ids = {r[0] for r in det_rows}

            # 2. Fetch all events in range
            ev_sql = (
                "SELECT event_id, event_type, schema_version, lane, occurred_at_utc, observed_at_utc, "
                "monotonic_ts, actor_kind, actor_identity, actor_display_name, resource_kind, "
                "resource_identity, resource_display_name, completeness, source_status, "
                "sampling_interval_seconds, quality_notes_json, coalesced_count, payload_json, "
                "episode_id "
                "FROM events "
                "WHERE occurred_at_utc >= ? AND occurred_at_utc <= ? "
                "ORDER BY occurred_at_utc ASC, event_id ASC;"
            )
            raw_event_rows = conn.execute(ev_sql, (from_str, to_str)).fetchall()

        schema_versions_seen: set[int] = set()
        drift_notes: list[str] = []
        events_to_replay: list[Event[Any]] = []

        for row in raw_event_rows:
            (
                eid, ev_type_str, s_ver, lane_str, occ_str, obs_str,
                mono_ts, act_kind, act_id, act_disp, res_kind, res_id, res_disp,
                comp_str, status_str, samp_interval, q_notes_str, coalesced,
                payload_str, ep_id,
            ) = row

            schema_versions_seen.add(s_ver)

            if s_ver != CURRENT_SCHEMA_VERSION:
                note = f"Event {eid} has schema_version={s_ver} (current={CURRENT_SCHEMA_VERSION})"
                if not request.allow_schema_drift:
                    raise SchemaDriftError(
                        f"Schema drift detected: {note}. Replay refused unless allow_schema_drift=True."
                    )
                drift_notes.append(note)

            ev_type = EventType(ev_type_str)
            try:
                payload_dict = json.loads(payload_str)
            except Exception:
                payload_dict = {}

            payload_obj = _deserialize_payload(ev_type, payload_dict)

            actor_ref = (
                ActorRef(kind=RefKind(act_kind), identity=act_id, display_name=act_disp)
                if act_id
                else None
            )
            resource_ref = (
                ResourceRef(kind=RefKind(res_kind), identity=res_id, display_name=res_disp)
                if res_id
                else None
            )

            try:
                notes_list = json.loads(q_notes_str)
            except Exception:
                notes_list = []

            quality = EventQuality(
                completeness=Completeness(comp_str),
                source_status=ObservationStatus(status_str),
                sampling_interval_seconds=samp_interval,
                notes=tuple(notes_list),
            )

            evt = Event(
                event_id=eid,
                event_type=ev_type,
                schema_version=CURRENT_SCHEMA_VERSION,
                lane=EventLane(lane_str),
                occurred_at_utc=parse_utc(occ_str),
                observed_at_utc=parse_utc(obs_str),
                monotonic_ts=mono_ts,
                source_observation_ids=(eid,),
                actor=actor_ref,
                resource=resource_ref,
                payload=payload_obj,
                quality=quality,
                coalesced_count=coalesced,
            )
            events_to_replay.append(evt)

        # 3. Instantiate fresh detection and episode engines
        window = EventWindow(max_events=2000, max_age_seconds=3600.0)
        series = MetricSeriesBuffer(max_samples_per_key=200, max_keys=100)
        suppressor = AlertStormSuppressor()
        detectors = (
            ConnectionSurgeRule(),
            MetricSpikeRule(),
            PressureCombinationRule(),
            RapidProcessSpawnRule(),
            ShortLivedProcessStormRule(),
            ThresholdFlappingRule(),
        )
        detection_engine = DetectionEngine(
            detectors=detectors,
            window=window,
            series=series,
            suppressor=suppressor,
        )
        episode_engine = EpisodeEngine(config=self._episode_config)

        detections_produced: list[Detection] = []
        episodes_produced: dict[str, Episode] = {}

        # 4. Feed events chronologically
        for evt in events_to_replay:
            dets = detection_engine.handle_event(evt)
            detections_produced.extend(dets)

            ep_changes = episode_engine.ingest(evt)
            for chg in ep_changes:
                episodes_produced[chg.episode.episode_id] = chg.episode

            tick_changes = episode_engine.tick(evt.occurred_at_utc)
            for chg in tick_changes:
                episodes_produced[chg.episode.episode_id] = chg.episode

        # Finalize episode tick at to_utc
        final_tick = episode_engine.tick(request.to_utc)
        for chg in final_tick:
            episodes_produced[chg.episode.episode_id] = chg.episode

        # 5. Evaluate detection ID matches
        produced_detection_ids = {d.detection_id for d in detections_produced}
        matched = tuple(sorted(stored_detection_ids & produced_detection_ids))
        unmatched = tuple(sorted(stored_detection_ids - produced_detection_ids))
        new_ids = tuple(sorted(produced_detection_ids - stored_detection_ids))

        all_episodes = tuple(
            sorted(episodes_produced.values(), key=lambda ep: (ep.opened_at_utc, ep.episode_id))
        )
        all_detections = tuple(
            sorted(detections_produced, key=lambda d: (d.detected_at_utc, d.detection_id))
        )

        # 6. Compute deterministic output fingerprint
        canonical_summary: dict[str, Any] = {
            "events_replayed": len(events_to_replay),
            "detections": [
                {
                    "id": d.detection_id,
                    "rule": d.rule_id,
                    "scope": d.scope_key,
                    "time": format_utc(d.detected_at_utc),
                    "summary": d.summary,
                }
                for d in all_detections
            ],
            "episodes": [
                {
                    "id": ep.episode_id,
                    "state": ep.state.value,
                    "opened": format_utc(ep.opened_at_utc),
                    "summary": ep.summary,
                }
                for ep in all_episodes
            ],
            "matched_ids": list(matched),
            "unmatched_ids": list(unmatched),
            "new_ids": list(new_ids),
            "schema_versions": sorted(schema_versions_seen),
            "drift_notes": drift_notes,
            "coverage": {
                "from": format_utc(coverage.requested_from_utc),
                "to": format_utc(coverage.requested_to_utc),
                "fully_covered": coverage.fully_covered,
                "uncovered_reason": coverage.uncovered_reason,
            },
        }
        output_fp = fingerprint(canonical_json(canonical_summary))

        return ReplayResult(
            events_replayed=len(events_to_replay),
            detections_produced=all_detections,
            episodes_produced=all_episodes,
            matched_stored_detection_ids=matched,
            unmatched_stored_detection_ids=unmatched,
            new_detection_ids=new_ids,
            schema_versions_seen=tuple(sorted(schema_versions_seen)),
            drift_notes=tuple(drift_notes),
            coverage=coverage,
            output_fingerprint=output_fp,
        )
