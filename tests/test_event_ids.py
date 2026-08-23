"""Tests for deterministic ID generation.

Covers uuid5 determinism, uniqueness, and sequential test double.
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.core.events.envelope import EventType
from cortex_v1.core.events.ids import (
    CORTEX_ID_NAMESPACE,
    SequentialIdGenerator,
    Uuid5IdGenerator,
)


def test_uuid5_id_generator_is_deterministic_for_same_inputs() -> None:
    """Replay-breaking IDs: same inputs must produce the same ID."""
    gen = Uuid5IdGenerator()
    id1 = gen.new_event_id(
        event_type=EventType.PROCESS_STARTED,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        source_observation_ids=("obs-001",),
        payload_fingerprint="abc123",
    )
    id2 = gen.new_event_id(
        event_type=EventType.PROCESS_STARTED,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        source_observation_ids=("obs-001",),
        payload_fingerprint="abc123",
    )
    assert id1 == id2


def test_uuid5_id_generator_differs_for_different_inputs() -> None:
    """ID collisions: different inputs must produce different IDs."""
    gen = Uuid5IdGenerator()
    id1 = gen.new_event_id(
        event_type=EventType.PROCESS_STARTED,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        source_observation_ids=("obs-001",),
        payload_fingerprint="abc123",
    )
    id2 = gen.new_event_id(
        event_type=EventType.PROCESS_STARTED,
        occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        source_observation_ids=("obs-002",),  # different
        payload_fingerprint="abc123",
    )
    assert id1 != id2


def test_uuid5_detection_id_is_deterministic() -> None:
    """Detection IDs must also be deterministic."""
    gen = Uuid5IdGenerator()
    id1 = gen.new_detection_id(
        rule_id="threshold_breach.v1",
        rule_version="1.0.0",
        window_start_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        window_end_utc=datetime(2026, 8, 23, 12, 5, 0, tzinfo=UTC),
        evidence_fingerprint="def456",
    )
    id2 = gen.new_detection_id(
        rule_id="threshold_breach.v1",
        rule_version="1.0.0",
        window_start_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        window_end_utc=datetime(2026, 8, 23, 12, 5, 0, tzinfo=UTC),
        evidence_fingerprint="def456",
    )
    assert id1 == id2


def test_sequential_id_generator_is_ordered_and_unique() -> None:
    """Test-double correctness: sequential IDs must be ordered and unique."""
    gen = SequentialIdGenerator()
    ids: list[str] = []
    for _ in range(5):
        eid = gen.new_event_id(
            event_type=EventType.PROCESS_STARTED,
            occurred_at_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
            source_observation_ids=("obs-001",),
            payload_fingerprint="abc",
        )
        ids.append(eid)

    # All unique
    assert len(set(ids)) == len(ids)
    # Ordered (lexicographic)
    assert ids == sorted(ids)

    # Detection IDs are also sequential and distinct from event IDs
    did = gen.new_detection_id(
        rule_id="test",
        rule_version="1.0.0",
        window_start_utc=datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        window_end_utc=datetime(2026, 8, 23, 12, 5, 0, tzinfo=UTC),
        evidence_fingerprint="abc",
    )
    assert did.startswith("det-")
    assert did not in ids


def test_cortex_id_namespace_is_stable() -> None:
    """The namespace UUID must never change — it would break all replay IDs."""
    import uuid
    assert CORTEX_ID_NAMESPACE == uuid.UUID("6f1b3f0e-1d5e-5a6b-9c2d-3e4f5a6b7c8d")
