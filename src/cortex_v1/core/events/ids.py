"""Deterministic ID generation for events and detections.

Production uses UUID5 over a fixed namespace + canonical JSON of inputs.
Tests use a sequential generator producing ordered, human-readable IDs.

Why UUID5 and not UUID4: replay determinism is a Phase 3 gate. If IDs
are random, you cannot prove a replay is identical.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Protocol

from cortex_v1.core.events.envelope import EventType
from cortex_v1.core.events.serialization import canonical_json

__all__ = [
    "CORTEX_ID_NAMESPACE",
    "IdGenerator",
    "Uuid5IdGenerator",
    "SequentialIdGenerator",
]

# Fixed namespace UUID — never regenerate
CORTEX_ID_NAMESPACE = uuid.UUID("6f1b3f0e-1d5e-5a6b-9c2d-3e4f5a6b7c8d")


class IdGenerator(Protocol):
    """Protocol for deterministic ID generation."""

    def new_event_id(
        self,
        *,
        event_type: EventType,
        occurred_at_utc: datetime,
        source_observation_ids: tuple[str, ...],
        payload_fingerprint: str,
    ) -> str:
        """Generate a deterministic event ID from its inputs."""
        ...

    def new_detection_id(
        self,
        *,
        rule_id: str,
        rule_version: str,
        window_start_utc: datetime,
        window_end_utc: datetime,
        evidence_fingerprint: str,
    ) -> str:
        """Generate a deterministic detection ID from its inputs."""
        ...


class Uuid5IdGenerator:
    """Production and replay ID generator using deterministic UUID5.

    Same inputs always produce the same ID. This is critical for
    proving replay determinism in Phase 3.
    """

    def new_event_id(
        self,
        *,
        event_type: EventType,
        occurred_at_utc: datetime,
        source_observation_ids: tuple[str, ...],
        payload_fingerprint: str,
    ) -> str:
        name = canonical_json({
            "event_type": event_type.value,
            "occurred_at_utc": occurred_at_utc.isoformat(),
            "source_observation_ids": list(source_observation_ids),
            "payload_fingerprint": payload_fingerprint,
        })
        return str(uuid.uuid5(CORTEX_ID_NAMESPACE, name))

    def new_detection_id(
        self,
        *,
        rule_id: str,
        rule_version: str,
        window_start_utc: datetime,
        window_end_utc: datetime,
        evidence_fingerprint: str,
    ) -> str:
        name = canonical_json({
            "rule_id": rule_id,
            "rule_version": rule_version,
            "window_start_utc": window_start_utc.isoformat(),
            "window_end_utc": window_end_utc.isoformat(),
            "evidence_fingerprint": evidence_fingerprint,
        })
        return str(uuid.uuid5(CORTEX_ID_NAMESPACE, name))


class SequentialIdGenerator:
    """Test-only ID generator producing ordered, human-readable IDs.

    Event IDs: "evt-000001", "evt-000002", ...
    Detection IDs: "det-000001", "det-000002", ...
    """

    def __init__(self) -> None:
        self._event_counter: int = 0
        self._detection_counter: int = 0

    def new_event_id(
        self,
        *,
        event_type: EventType,
        occurred_at_utc: datetime,
        source_observation_ids: tuple[str, ...],
        payload_fingerprint: str,
    ) -> str:
        self._event_counter += 1
        return f"evt-{self._event_counter:06d}"

    def new_detection_id(
        self,
        *,
        rule_id: str,
        rule_version: str,
        window_start_utc: datetime,
        window_end_utc: datetime,
        evidence_fingerprint: str,
    ) -> str:
        self._detection_counter += 1
        return f"det-{self._detection_counter:06d}"
