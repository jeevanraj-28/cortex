"""Tests for all five sample promoters (CPU, Memory, Process, Network, Disk).
"""
from __future__ import annotations

from typing import Any

from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.events.envelope import Completeness, EventType
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.events.promoters.cpu import CpuPromoter
from cortex_v1.core.events.promoters.disk import DiskPromoter
from cortex_v1.core.events.promoters.memory import MemoryPromoter
from cortex_v1.core.events.promoters.network import NetworkPromoter
from cortex_v1.core.events.promoters.process import ProcessPromoter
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


def _make_result(
    observer_id: str,
    data: Any,
    seq: int = 1,
    status: ObservationStatus = ObservationStatus.SUCCESS,
    mono: float = 1000.0,
    utc: str = "2026-08-23T12:00:00+00:00",
) -> ObservationResult[Any]:
    return ObservationResult(
        observation_id=f"obs-{observer_id}-{seq}",
        observer_id=observer_id,
        observer_version="1.0.0",
        sequence=seq,
        observed_at_utc=utc,
        monotonic_ts=mono,
        duration_ms=1.0,
        status=status,
        data=data,
        quality=ObservationQuality(completeness=1.0 if status == ObservationStatus.SUCCESS else 0.0),
        capability_status=CapabilityStatus.SUPPORTED,
        mechanism="mock",
        error_code=None if status == ObservationStatus.SUCCESS else "MOCK_ERROR",
    )


# ---------------------------------------------------------------------------
# Universal Promoter Rules
# ---------------------------------------------------------------------------

def test_promoter_emits_nothing_on_unavailable_or_failed_result() -> None:
    id_gen = SequentialIdGenerator()
    promoter = CpuPromoter(id_generator=id_gen)
    failed_res = _make_result("cpu", data=None, status=ObservationStatus.FAILED)
    unavail_res = _make_result("cpu", data=None, status=ObservationStatus.UNAVAILABLE)

    assert promoter.promote(failed_res) == ()
    assert promoter.promote(unavail_res) == ()


def test_promoter_resets_baseline_after_gap_and_marks_next_event_partial() -> None:
    id_gen = SequentialIdGenerator()
    promoter = CpuPromoter(
        id_generator=id_gen,
        enter_percent=85.0,
        exit_percent=75.0,
        min_consecutive_samples=1,
    )

    # 1. Normal success
    res1 = _make_result("cpu", CpuSnapshot(percent=50.0, core_count=4, per_core_percent=(50.0,)), seq=1)
    promoter.promote(res1)

    # 2. Gap (failed observation)
    gap_res = _make_result("cpu", data=None, seq=2, status=ObservationStatus.FAILED)
    promoter.promote(gap_res)

    # 3. High CPU immediately after gap -> should carry Completeness.PARTIAL and note
    res3 = _make_result("cpu", CpuSnapshot(percent=90.0, core_count=4, per_core_percent=(90.0,)), seq=3)
    events = promoter.promote(res3)
    assert len(events) == 1
    assert events[0].quality.completeness == Completeness.PARTIAL
    assert "baseline reset after observation gap" in events[0].quality.notes


def test_all_events_carry_nonempty_source_observation_ids() -> None:
    id_gen = SequentialIdGenerator()
    promoter = CpuPromoter(id_generator=id_gen, enter_percent=85.0, min_consecutive_samples=1)
    res = _make_result("cpu", CpuSnapshot(percent=90.0, core_count=4, per_core_percent=(90.0,)))
    events = promoter.promote(res)
    assert len(events) == 1
    assert len(events[0].source_observation_ids) >= 1
    assert events[0].source_observation_ids[0] == res.observation_id


# ---------------------------------------------------------------------------
# Process Promoter Tests
# ---------------------------------------------------------------------------

def test_process_promoter_emits_started_and_exited_using_pid_plus_create_time() -> None:
    id_gen = SequentialIdGenerator()
    promoter = ProcessPromoter(id_generator=id_gen)

    p1 = ProcessEntry(pid=100, create_time_epoch=1000.0, name="app1.exe", ppid=1, cpu_percent=1.0, memory_bytes=1000, status="running", username="user")
    p2 = ProcessEntry(pid=200, create_time_epoch=1000.0, name="app2.exe", ppid=1, cpu_percent=1.0, memory_bytes=1000, status="running", username="user")

    # Sample 1: establishes baseline (p1)
    res1 = _make_result("process", ProcessSnapshot(processes=(p1,), total_process_count=1, was_truncated=False), seq=1, mono=1000.0)
    events1 = promoter.promote(res1)
    assert len(events1) == 0

    # Sample 2: p2 started
    res2 = _make_result("process", ProcessSnapshot(processes=(p1, p2), total_process_count=2, was_truncated=False), seq=2, mono=1005.0)
    events2 = promoter.promote(res2)
    assert len(events2) == 1
    assert events2[0].event_type == EventType.PROCESS_STARTED
    assert events2[0].payload.pid == 200

    # Sample 3: p1 exited
    res3 = _make_result("process", ProcessSnapshot(processes=(p2,), total_process_count=1, was_truncated=False), seq=3, mono=1010.0)
    events3 = promoter.promote(res3)
    assert len(events3) == 1
    assert events3[0].event_type == EventType.PROCESS_EXITED
    assert events3[0].payload.pid == 100


def test_process_promoter_treats_pid_reuse_as_exit_plus_start_not_continuation() -> None:
    id_gen = SequentialIdGenerator()
    promoter = ProcessPromoter(id_generator=id_gen)

    # PID 100 with create_time 1000.0
    p1 = ProcessEntry(pid=100, create_time_epoch=1000.0, name="old_app.exe", ppid=1, cpu_percent=1.0, memory_bytes=1000, status="running", username="user")
    res1 = _make_result("process", ProcessSnapshot(processes=(p1,), total_process_count=1, was_truncated=False), seq=1, mono=1000.0)
    promoter.promote(res1)

    # Sample 2: PID 100 reused with create_time 1005.0
    p1_reused = ProcessEntry(pid=100, create_time_epoch=1005.0, name="new_app.exe", ppid=1, cpu_percent=1.0, memory_bytes=1000, status="running", username="user")
    res2 = _make_result("process", ProcessSnapshot(processes=(p1_reused,), total_process_count=1, was_truncated=False), seq=2, mono=1010.0)
    events = promoter.promote(res2)

    assert len(events) == 2
    types = {e.event_type for e in events}
    assert types == {EventType.PROCESS_EXITED, EventType.PROCESS_STARTED}


def test_process_exit_code_is_none_with_not_observable_marker() -> None:
    id_gen = SequentialIdGenerator()
    promoter = ProcessPromoter(id_generator=id_gen)

    p1 = ProcessEntry(pid=100, create_time_epoch=1000.0, name="app.exe", ppid=1, cpu_percent=1.0, memory_bytes=1000, status="running", username="user")
    res1 = _make_result("process", ProcessSnapshot(processes=(p1,), total_process_count=1, was_truncated=False), seq=1, mono=1000.0)
    promoter.promote(res1)

    res2 = _make_result("process", ProcessSnapshot(processes=(), total_process_count=0, was_truncated=False), seq=2, mono=1010.0)
    events = promoter.promote(res2)
    assert len(events) == 1
    assert events[0].payload.exit_code is None
    assert events[0].payload.exit_code_availability == "NOT_OBSERVABLE"


# ---------------------------------------------------------------------------
# CPU Promoter Tests
# ---------------------------------------------------------------------------

def test_cpu_promoter_hysteresis_emits_one_enter_and_one_exit_for_flapping_input() -> None:
    id_gen = SequentialIdGenerator()
    promoter = CpuPromoter(
        id_generator=id_gen,
        enter_percent=85.0,
        exit_percent=75.0,
        min_consecutive_samples=2,
    )

    # Sequence of readings: 90, 90 (enter), 80, 80 (stays entered), 70, 70 (exit)
    readings = [90.0, 90.0, 80.0, 80.0, 70.0, 70.0]
    all_events: list[Any] = []
    for i, val in enumerate(readings):
        res = _make_result("cpu", CpuSnapshot(percent=val, core_count=4, per_core_percent=(val,)), seq=i + 1)
        all_events.extend(promoter.promote(res))

    assert len(all_events) == 2
    assert all_events[0].payload.direction == "ENTERED"
    assert all_events[1].payload.direction == "EXITED"


def test_cpu_promoter_requires_min_consecutive_samples_before_entering() -> None:
    id_gen = SequentialIdGenerator()
    promoter = CpuPromoter(id_generator=id_gen, enter_percent=85.0, min_consecutive_samples=2)

    # 1 sample of high CPU does not enter
    res1 = _make_result("cpu", CpuSnapshot(percent=90.0, core_count=4, per_core_percent=(90.0,)), seq=1)
    assert promoter.promote(res1) == ()

    # 2nd sample of high CPU confirms and enters
    res2 = _make_result("cpu", CpuSnapshot(percent=90.0, core_count=4, per_core_percent=(90.0,)), seq=2)
    events = promoter.promote(res2)
    assert len(events) == 1
    assert events[0].payload.direction == "ENTERED"


# ---------------------------------------------------------------------------
# Memory Promoter Tests
# ---------------------------------------------------------------------------

def test_memory_promoter_emits_only_on_level_change() -> None:
    id_gen = SequentialIdGenerator()
    promoter = MemoryPromoter(id_generator=id_gen)

    # 1. Normal (available 30%)
    res1 = _make_result("memory", MemorySnapshot(100, 30, 70, 70.0, 70, 100, 70.0), seq=1)
    events1 = promoter.promote(res1)
    assert len(events1) == 0  # Initial baseline level is NORMAL

    # 2. Still Normal (available 25%) -> no event
    res2 = _make_result("memory", MemorySnapshot(100, 25, 75, 75.0, 75, 100, 75.0), seq=2)
    events2 = promoter.promote(res2)
    assert len(events2) == 0

    # 3. Elevated (available 18%) -> transition NORMAL -> ELEVATED
    res3 = _make_result("memory", MemorySnapshot(100, 18, 82, 82.0, 82, 100, 82.0), seq=3)
    events3 = promoter.promote(res3)
    assert len(events3) == 1
    assert events3[0].payload.previous_level == "NORMAL"
    assert events3[0].payload.new_level == "ELEVATED"


def test_memory_promoter_uses_available_bytes_not_cache_as_pressure() -> None:
    id_gen = SequentialIdGenerator()
    promoter = MemoryPromoter(id_generator=id_gen)
    # Available is 30% -> NORMAL even if used_bytes is 70%
    res = _make_result("memory", MemorySnapshot(total_bytes=100, available_bytes=30, used_bytes=70, percent=70.0, commit_total_bytes=70, commit_limit_bytes=100, pressure_percent=70.0))
    events = promoter.promote(res)
    assert len(events) == 0  # Still NORMAL


# ---------------------------------------------------------------------------
# Network Promoter Tests
# ---------------------------------------------------------------------------

def test_network_promoter_detects_counter_reset_and_does_not_emit_negative_rates() -> None:
    id_gen = SequentialIdGenerator()
    promoter = NetworkPromoter(id_generator=id_gen)

    # Sample 1: 1000 bytes sent
    nic1 = NicCounters(nic_name="eth0", bytes_sent=1000, bytes_received=1000, packets_sent=10, packets_received=10)
    res1 = _make_result("network", NetworkSnapshot(nic_counters=(nic1,), connections=(), connection_count=0), seq=1, mono=1000.0)
    promoter.promote(res1)

    # Sample 2: Counter reset (bytes_sent dropped to 200)
    nic2 = NicCounters(nic_name="eth0", bytes_sent=200, bytes_received=200, packets_sent=2, packets_received=2)
    res2 = _make_result("network", NetworkSnapshot(nic_counters=(nic2,), connections=(), connection_count=0), seq=2, mono=1005.0)
    events = promoter.promote(res2)
    # Must not raise and must not emit negative rate events
    assert all(getattr(e.payload, "read_bytes_per_second", 0) >= 0 for e in events if hasattr(e.payload, "read_bytes_per_second"))


def test_network_promoter_marks_attribution_unavailable_without_pid() -> None:
    id_gen = SequentialIdGenerator()
    promoter = NetworkPromoter(id_generator=id_gen)

    conn = ConnectionInfo(family="AF_INET", conn_type="SOCK_STREAM", local_addr="127.0.0.1:80", remote_addr="10.0.0.1:443", status="ESTABLISHED", pid=None)
    res1 = _make_result("network", NetworkSnapshot(nic_counters=(), connections=(), connection_count=0), seq=1)
    promoter.promote(res1)

    res2 = _make_result("network", NetworkSnapshot(nic_counters=(), connections=(conn,), connection_count=1), seq=2)
    events = promoter.promote(res2)
    assert len(events) == 1
    assert events[0].event_type == EventType.NETWORK_CONNECTION_OPENED
    assert events[0].payload.pid is None
    assert events[0].payload.attribution_available is False


# ---------------------------------------------------------------------------
# Disk Promoter Tests
# ---------------------------------------------------------------------------

def test_disk_promoter_rates_are_per_second_over_actual_elapsed_interval() -> None:
    id_gen = SequentialIdGenerator()
    promoter = DiskPromoter(id_generator=id_gen)

    # Volume: C:
    # Sample 1: mono=1000.0, 0 bytes read
    v1 = DiskVolumeCounters(device="C:", read_bytes=0, write_bytes=0, read_count=0, write_count=0)
    res1 = _make_result("disk", DiskSnapshot(volumes=(v1,)), seq=1, mono=1000.0)
    promoter.promote(res1)

    # Sample 2: mono=1002.0 (elapsed 2.0s), 200_000_000 bytes read -> 100 MB/s -> HIGH activity
    v2 = DiskVolumeCounters(device="C:", read_bytes=200_000_000, write_bytes=0, read_count=100, write_count=0)
    res2 = _make_result("disk", DiskSnapshot(volumes=(v2,)), seq=2, mono=1002.0)
    events = promoter.promote(res2)

    assert len(events) == 1
    assert events[0].event_type == EventType.DISK_ACTIVITY_CHANGED
    assert events[0].payload.new_level == "HIGH"
    assert events[0].payload.read_bytes_per_second == 100_000_000.0
    assert events[0].payload.elapsed_seconds == 2.0
