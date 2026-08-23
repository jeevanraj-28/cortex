"""CPU observation to CPU_THRESHOLD_CROSSED event promoter.

Implements two-state hysteresis (BELOW / ABOVE) with consecutive sample confirmation
to eliminate alerting jitter/flapping.
"""
from __future__ import annotations

from typing import Any

from cortex_v1.core.contracts import ObservationResult, ObservationStatus
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.ids import IdGenerator
from cortex_v1.core.events.payloads import CpuThresholdCrossedPayload
from cortex_v1.core.events.promoters.base import parse_observed_utc
from cortex_v1.core.events.serialization import fingerprint
from cortex_v1.core.snapshots import CpuSnapshot

__all__ = ["CpuPromoter"]


class CpuPromoter:
    """Promotes CpuSnapshot to CPU_THRESHOLD_CROSSED events."""

    def __init__(
        self,
        id_generator: IdGenerator,
        enter_percent: float = 85.0,
        exit_percent: float = 75.0,
        min_consecutive_samples: int = 2,
    ) -> None:
        if enter_percent <= exit_percent:
            raise ValueError(f"enter_percent ({enter_percent}) must be > exit_percent ({exit_percent})")
        if min_consecutive_samples <= 0:
            raise ValueError(f"min_consecutive_samples must be > 0, got {min_consecutive_samples}")

        self._id_gen: IdGenerator = id_generator
        self._enter_percent: float = enter_percent
        self._exit_percent: float = exit_percent
        self._min_consecutive: int = min_consecutive_samples

        self._state: str = "BELOW"  # "BELOW" | "ABOVE"
        self._consecutive_count: int = 0
        self._had_gap: bool = False
        self._prev_obs_id: str | None = None

    @property
    def observer_name(self) -> str:
        return "cpu"

    def reset(self) -> None:
        """Reset internal state on observation gap."""
        self._state = "BELOW"
        self._consecutive_count = 0
        self._had_gap = True
        self._prev_obs_id = None

    def promote(self, result: ObservationResult[Any]) -> tuple[Event[CpuThresholdCrossedPayload], ...]:
        """Evaluate CPU snapshot and emit threshold crossed events on state change."""
        if result.status not in (ObservationStatus.SUCCESS, ObservationStatus.PARTIAL) or not isinstance(
            result.data, CpuSnapshot
        ):
            self.reset()
            return ()

        snapshot: CpuSnapshot = result.data
        if snapshot.percent is None:
            return ()
        cpu_val: float = snapshot.percent
        emitted_events: list[Event[CpuThresholdCrossedPayload]] = []
        occurred_dt = parse_observed_utc(result.observed_at_utc)

        if self._state == "BELOW":
            if cpu_val >= self._enter_percent:
                self._consecutive_count += 1
                if self._consecutive_count >= self._min_consecutive:
                    self._state = "ABOVE"
                    self._consecutive_count = 0
                    payload = CpuThresholdCrossedPayload(
                        direction="ENTERED",
                        threshold_percent=self._enter_percent,
                        actual_percent=cpu_val,
                        consecutive_samples=self._min_consecutive,
                    )
                    evt = self._create_event(result, payload, occurred_dt)
                    emitted_events.append(evt)
            else:
                self._consecutive_count = 0
        else:  # self._state == "ABOVE"
            if cpu_val <= self._exit_percent:
                self._consecutive_count += 1
                if self._consecutive_count >= self._min_consecutive:
                    self._state = "BELOW"
                    self._consecutive_count = 0
                    payload = CpuThresholdCrossedPayload(
                        direction="EXITED",
                        threshold_percent=self._exit_percent,
                        actual_percent=cpu_val,
                        consecutive_samples=self._min_consecutive,
                    )
                    evt = self._create_event(result, payload, occurred_dt)
                    emitted_events.append(evt)
            else:
                self._consecutive_count = 0

        self._prev_obs_id = result.observation_id
        if self._had_gap and emitted_events:
            self._had_gap = False

        return tuple(emitted_events)

    def _create_event(
        self,
        result: ObservationResult[Any],
        payload: CpuThresholdCrossedPayload,
        occurred_dt: Any,
    ) -> Event[CpuThresholdCrossedPayload]:
        source_ids = (
            (self._prev_obs_id, result.observation_id)
            if self._prev_obs_id and self._prev_obs_id != result.observation_id
            else (result.observation_id,)
        )
        completeness = (
            Completeness.PARTIAL
            if self._had_gap or result.status == ObservationStatus.PARTIAL
            else Completeness.COMPLETE
        )
        notes = ("baseline reset after observation gap",) if self._had_gap else ()
        fp = fingerprint(payload)
        event_id = self._id_gen.new_event_id(
            event_type=EventType.CPU_THRESHOLD_CROSSED,
            occurred_at_utc=occurred_dt,
            source_observation_ids=source_ids,
            payload_fingerprint=fp,
        )

        return Event(
            event_id=event_id,
            event_type=EventType.CPU_THRESHOLD_CROSSED,
            schema_version=1,
            lane=EventLane.METRIC,
            occurred_at_utc=occurred_dt,
            observed_at_utc=occurred_dt,
            monotonic_ts=result.monotonic_ts,
            source_observation_ids=source_ids,
            actor=ActorRef(kind=RefKind.SYSTEM, identity="system:cpu", display_name="CPU"),
            resource=None,
            payload=payload,
            quality=EventQuality(
                completeness=completeness,
                source_status=result.status,
                sampling_interval_seconds=None,
                notes=notes,
            ),
            coalesced_count=0,
        )
