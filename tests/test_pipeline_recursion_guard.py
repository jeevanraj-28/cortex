"""Tests for EventPromotionPipeline recursion guard integration (§F.14).

Verifies:
- Pipeline without recursion guard behaves identically (regression prevention)
- Own process identity produces zero process events (the recursion bug)
- Own network connections produce zero network events
- Suppressed self-events are counted and verifiable
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.events.bus import EventBus
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.events.pipeline import EventPromotionPipeline
from cortex_v1.core.selfmon.contracts import SelfIdentity
from cortex_v1.core.selfmon.recursion_guard import RecursionGuard
from cortex_v1.core.snapshots import (
    ConnectionInfo,
    NetworkSnapshot,
    ProcessEntry,
    ProcessSnapshot,
)

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T0_ISO = "2026-08-23T10:00:00.000000Z"

_OBS_QUALITY = ObservationQuality(
    completeness=1.0,
    missing_fields=(),
    notes=None,
)


def _obs_result(obs_id: str, data: object, seq: int = 1, mono: float = 100.0) -> ObservationResult[object]:
    return ObservationResult(
        observation_id=f"obs-{obs_id}-{seq}",
        observer_id=obs_id,
        observer_version="1.0.0",
        sequence=seq,
        observed_at_utc=_T0_ISO,
        monotonic_ts=mono,
        duration_ms=1.0,
        status=ObservationStatus.SUCCESS,
        data=data,
        quality=_OBS_QUALITY,
        capability_status=CapabilityStatus.SUPPORTED,
        mechanism="test",
    )


@pytest.mark.asyncio
async def test_pipeline_without_recursion_guard_behaves_identically() -> None:
    """Regression: pipeline without recursion_guard promotes all process events normally."""
    bus = EventBus()
    pipeline = EventPromotionPipeline(
        bus=bus,
        id_generator=SequentialIdGenerator(),
        recursion_guard=None,
    )

    # 1. Baseline
    pipeline.promote_only(_obs_result("process", ProcessSnapshot(processes=(), total_process_count=0, was_truncated=False), seq=1, mono=100.0))

    # 2. Spawn event
    proc_snap = ProcessSnapshot(
        processes=(
            ProcessEntry(
                pid=100,
                create_time_epoch=1700000000.0,
                name="app.exe",
                ppid=None,
                cpu_percent=None,
                memory_bytes=None,
                status=None,
                username="user",
            ),
        ),
        total_process_count=1,
        was_truncated=False,
    )

    events = pipeline.promote_only(_obs_result("process", proc_snap, seq=2, mono=105.0))
    assert len(events) == 1
    assert events[0].actor is not None
    assert events[0].actor.identity == "pid:100@1700000000.000000"


@pytest.mark.asyncio
async def test_own_process_identity_produces_no_process_events() -> None:
    """The recursion bug: Cortex's own process is suppressed by the recursion guard."""
    bus = EventBus()
    self_id = SelfIdentity(pid=500, create_time_epoch=1700000000.0, identity="pid:500@1700000000.000000")
    guard = RecursionGuard(self_identity=self_id)

    pipeline = EventPromotionPipeline(
        bus=bus,
        id_generator=SequentialIdGenerator(),
        recursion_guard=guard,
    )

    # 1. Baseline
    pipeline.promote_only(_obs_result("process", ProcessSnapshot(processes=(), total_process_count=0, was_truncated=False), seq=1, mono=100.0))

    # 2. Promote spawn for other process + self process
    proc_snap = ProcessSnapshot(
        processes=(
            # 1. Other process -> must be promoted
            ProcessEntry(
                pid=100,
                create_time_epoch=1700000000.0,
                name="other.exe",
                ppid=None,
                cpu_percent=None,
                memory_bytes=None,
                status=None,
                username="user",
            ),
            # 2. Cortex process -> must be suppressed
            ProcessEntry(
                pid=500,
                create_time_epoch=1700000000.0,
                name="cortexd.exe",
                ppid=None,
                cpu_percent=None,
                memory_bytes=None,
                status=None,
                username="user",
            ),
        ),
        total_process_count=2,
        was_truncated=False,
    )

    events = pipeline.promote_only(_obs_result("process", proc_snap, seq=2, mono=105.0))
    assert len(events) == 1
    assert events[0].actor is not None
    assert events[0].actor.identity == "pid:100@1700000000.000000"
    assert guard.suppressed_count() == 1


@pytest.mark.asyncio
async def test_own_network_connections_produce_no_events() -> None:
    """Self network suppression: network connections owned by Cortex PID are suppressed."""
    bus = EventBus()
    self_id = SelfIdentity(pid=500, create_time_epoch=1700000000.0, identity="pid:500@1700000000.000000")
    guard = RecursionGuard(self_identity=self_id)

    pipeline = EventPromotionPipeline(
        bus=bus,
        id_generator=SequentialIdGenerator(),
        recursion_guard=guard,
    )

    net_snap = NetworkSnapshot(
        nic_counters=(),
        connections=(
            # Cortex socket connection
            ConnectionInfo(
                family="AF_INET",
                conn_type="SOCK_STREAM",
                local_addr="127.0.0.1:8000",
                remote_addr="127.0.0.1:54321",
                status="ESTABLISHED",
                pid=500,
            ),
            # Other process socket connection
            ConnectionInfo(
                family="AF_INET",
                conn_type="SOCK_STREAM",
                local_addr="10.0.0.1:443",
                remote_addr="93.184.216.34:54322",
                status="ESTABLISHED",
                pid=100,
            ),
        ),
        connection_count=2,
    )

    # First baseline
    pipeline.promote_only(_obs_result("network", NetworkSnapshot(nic_counters=(), connections=(), connection_count=0), seq=1, mono=100.0))
    # Second promotion
    events = pipeline.promote_only(_obs_result("network", net_snap, seq=2, mono=105.0))

    # Self-connection was filtered out
    for evt in events:
        if evt.actor:
            assert evt.actor.identity != "pid:500@1700000000.000000"
