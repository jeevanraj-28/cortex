"""Alert-Storm suppression and duplicate alert collapsing.

Collapses duplicate alerts within a cooldown window while preserving evidence,
recurrence counts, and honest scope isolation.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from cortex_v1.core.detection.contracts import Detection, EvidenceRef
from cortex_v1.core.detection.rules.base import generate_rule_detection_id

__all__ = [
    "AlertStormSuppressor",
]


@dataclass(slots=True)
class _ScopeState:
    initial_detection: Detection
    first_seen_utc: datetime
    last_seen_utc: datetime
    last_emitted_utc: datetime
    recurrence_count: int
    evidence_list: list[EvidenceRef]
    evidence_truncated: bool
    has_suppressed_updates: bool


class AlertStormSuppressor:
    """Collapses recurring detections within a configurable cooldown interval."""

    def __init__(
        self,
        cooldown_seconds: float = 60.0,
        max_scopes: int = 1000,
        max_evidence_per_scope: int = 50,
    ) -> None:
        if cooldown_seconds <= 0.0:
            raise ValueError(f"cooldown_seconds must be > 0.0, got {cooldown_seconds}")
        if max_scopes <= 0:
            raise ValueError(f"max_scopes must be > 0, got {max_scopes}")
        if max_evidence_per_scope <= 0:
            raise ValueError(f"max_evidence_per_scope must be > 0, got {max_evidence_per_scope}")

        self._cooldown_seconds: float = cooldown_seconds
        self._max_scopes: int = max_scopes
        self._max_evidence: int = max_evidence_per_scope

        self._scopes: OrderedDict[tuple[str, str], _ScopeState] = OrderedDict()
        self._total_admitted: int = 0
        self._total_suppressed: int = 0
        self._total_flushed: int = 0

    def admit(self, detection: Detection) -> tuple[Detection, ...]:
        """Admit a detection, returning it immediately if not currently in cooldown."""
        key = (detection.rule_id, detection.scope_key)
        now_utc = detection.detected_at_utc

        if key in self._scopes:
            state = self._scopes[key]
            elapsed = (now_utc - state.last_emitted_utc).total_seconds()
            if elapsed <= self._cooldown_seconds:
                # Within cooldown: suppress and accumulate
                state.last_seen_utc = max(state.last_seen_utc, now_utc)
                state.recurrence_count += 1
                state.has_suppressed_updates = True

                for ref in detection.evidence:
                    if len(state.evidence_list) < self._max_evidence:
                        if ref not in state.evidence_list:
                            state.evidence_list.append(ref)
                    else:
                        state.evidence_truncated = True

                self._scopes.move_to_end(key)
                self._total_suppressed += 1
                return ()

        # Outside cooldown or first occurrence
        if len(self._scopes) >= self._max_scopes:
            self._scopes.popitem(last=False)

        initial_evidence = list(detection.evidence[: self._max_evidence])
        truncated = detection.evidence_truncated or (len(detection.evidence) > self._max_evidence)

        state = _ScopeState(
            initial_detection=detection,
            first_seen_utc=detection.first_seen_utc,
            last_seen_utc=detection.last_seen_utc,
            last_emitted_utc=now_utc,
            recurrence_count=detection.recurrence_count,
            evidence_list=initial_evidence,
            evidence_truncated=truncated,
            has_suppressed_updates=False,
        )
        self._scopes[key] = state
        self._total_admitted += 1
        return (detection,)

    def flush_expired(self, now_utc: datetime) -> tuple[Detection, ...]:
        """Emit summary detections for scopes whose cooldown window has expired."""
        flushed: list[Detection] = []
        expired_keys: list[tuple[str, str]] = []

        for key, state in list(self._scopes.items()):
            elapsed_since_last_seen = (now_utc - state.last_seen_utc).total_seconds()
            if elapsed_since_last_seen >= self._cooldown_seconds:
                expired_keys.append(key)
                if state.has_suppressed_updates:
                    evidence_tuple = tuple(state.evidence_list)
                    evidence_ids = tuple(e.identifier for e in state.evidence_list)
                    det_id = generate_rule_detection_id(
                        state.initial_detection.rule_id,
                        state.initial_detection.scope_key,
                        now_utc,
                        evidence_ids,
                    )
                    final_det = Detection(
                        detection_id=det_id,
                        rule_id=state.initial_detection.rule_id,
                        rule_version=state.initial_detection.rule_version,
                        scope_key=state.initial_detection.scope_key,
                        detected_at_utc=now_utc,
                        window_start_utc=state.initial_detection.window_start_utc,
                        window_end_utc=max(state.initial_detection.window_end_utc, state.last_seen_utc),
                        severity=state.initial_detection.severity,
                        confidence=state.initial_detection.confidence,
                        summary=state.initial_detection.summary,
                        evidence=evidence_tuple,
                        evidence_truncated=state.evidence_truncated,
                        limitations=state.initial_detection.limitations,
                        recurrence_count=state.recurrence_count,
                        first_seen_utc=state.first_seen_utc,
                        last_seen_utc=state.last_seen_utc,
                    )
                    flushed.append(final_det)
                    self._total_flushed += 1

        for key in expired_keys:
            del self._scopes[key]

        return tuple(flushed)

    def stats(self) -> Mapping[str, int]:
        """Return suppressor telemetry."""
        return {
            "active_scopes": len(self._scopes),
            "total_admitted": self._total_admitted,
            "total_suppressed": self._total_suppressed,
            "total_flushed": self._total_flushed,
        }
