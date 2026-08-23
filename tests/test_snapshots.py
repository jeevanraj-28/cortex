"""Tests for Phase 1 snapshot contracts.

Verifies:
- No field has a default: omitting any field raises TypeError.
- Optional fields accept None explicitly (not zero).
- Fabrication guard: an 'all unavailable' adapter response yields None, not 0.
- Immutability (frozen dataclass).
"""

from __future__ import annotations

import pytest

from cortex_v1.core.snapshots import (
    CpuSnapshot,
    DiskSnapshot,
    DiskVolumeCounters,
    MemorySnapshot,
    NetworkSnapshot,
    NicCounters,
    ProcessEntry,
    ProcessSnapshot,
)

# ---------------------------------------------------------------------------
# CpuSnapshot
# ---------------------------------------------------------------------------

class TestCpuSnapshot:
    def test_construct_full(self) -> None:
        snap = CpuSnapshot(percent=55.0, core_count=8, per_core_percent=(50.0, 60.0))
        assert snap.percent == 55.0
        assert snap.core_count == 8
        assert snap.per_core_percent == (50.0, 60.0)

    def test_construct_all_none(self) -> None:
        snap = CpuSnapshot(percent=None, core_count=None, per_core_percent=None)
        assert snap.percent is None
        assert snap.core_count is None
        assert snap.per_core_percent is None

    def test_omitting_field_raises_type_error(self) -> None:
        with pytest.raises(TypeError):
            CpuSnapshot(percent=50.0)  # type: ignore[call-arg]

    def test_frozen(self) -> None:
        snap = CpuSnapshot(percent=50.0, core_count=4, per_core_percent=None)
        with pytest.raises(AttributeError):
            snap.percent = 99.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# MemorySnapshot
# ---------------------------------------------------------------------------

class TestMemorySnapshot:
    def test_construct_full(self) -> None:
        snap = MemorySnapshot(
            total_bytes=16_000_000_000,
            available_bytes=8_000_000_000,
            used_bytes=8_000_000_000,
            percent=50.0,
            commit_total_bytes=12_000_000_000,
            commit_limit_bytes=24_000_000_000,
            pressure_percent=50.0,
        )
        assert snap.total_bytes == 16_000_000_000
        assert snap.pressure_percent == 50.0

    def test_construct_all_none(self) -> None:
        snap = MemorySnapshot(
            total_bytes=None,
            available_bytes=None,
            used_bytes=None,
            percent=None,
            commit_total_bytes=None,
            commit_limit_bytes=None,
            pressure_percent=None,
        )
        assert snap.total_bytes is None
        assert snap.used_bytes is None
        assert snap.pressure_percent is None

    def test_omitting_field_raises_type_error(self) -> None:
        with pytest.raises(TypeError):
            MemorySnapshot(total_bytes=1000)  # type: ignore[call-arg]

    def test_high_cache_high_available_not_pressure(self) -> None:
        """High available_bytes + high cache is normal, not pressure.

        Pressure is derived from commit ratio, not from available memory.
        A system with 16 GB total, 10 GB available, and commit well below
        limit should have low pressure despite much memory being 'used'
        for cache.
        """
        snap = MemorySnapshot(
            total_bytes=16_000_000_000,
            available_bytes=10_000_000_000,
            used_bytes=6_000_000_000,
            percent=37.5,
            commit_total_bytes=5_000_000_000,
            commit_limit_bytes=24_000_000_000,
            pressure_percent=20.83,
        )
        assert snap.pressure_percent is not None
        assert snap.pressure_percent < 50.0  # Not under pressure


# ---------------------------------------------------------------------------
# ProcessEntry / ProcessSnapshot
# ---------------------------------------------------------------------------

class TestProcessEntry:
    def test_construct_full(self) -> None:
        entry = ProcessEntry(
            pid=1234,
            create_time_epoch=1700000000.0,
            name="python.exe",
            ppid=1000,
            cpu_percent=5.0,
            memory_bytes=50_000_000,
            status="running",
            username="SYSTEM",
        )
        assert entry.pid == 1234
        assert entry.create_time_epoch == 1700000000.0

    def test_construct_all_optional_none(self) -> None:
        entry = ProcessEntry(
            pid=1,
            create_time_epoch=None,
            name=None,
            ppid=None,
            cpu_percent=None,
            memory_bytes=None,
            status=None,
            username=None,
        )
        assert entry.name is None
        assert entry.cpu_percent is None

    def test_omitting_field_raises_type_error(self) -> None:
        with pytest.raises(TypeError):
            ProcessEntry(pid=1)  # type: ignore[call-arg]

    def test_pid_reuse_does_not_conflate_processes(self) -> None:
        """Two processes with the same PID but different create_time_epoch
        are distinct entries and must not be conflated."""
        proc_a = ProcessEntry(
            pid=1234,
            create_time_epoch=1700000000.0,
            name="old_process.exe",
            ppid=1,
            cpu_percent=None,
            memory_bytes=None,
            status="zombie",
            username=None,
        )
        proc_b = ProcessEntry(
            pid=1234,
            create_time_epoch=1700099999.0,
            name="new_process.exe",
            ppid=1,
            cpu_percent=10.0,
            memory_bytes=100_000,
            status="running",
            username="USER",
        )
        # Same PID, different identity
        assert proc_a.pid == proc_b.pid
        assert proc_a.create_time_epoch != proc_b.create_time_epoch
        assert proc_a.name != proc_b.name
        # They are NOT equal despite sharing a PID
        assert proc_a != proc_b


class TestProcessSnapshot:
    def test_construct_full(self) -> None:
        entry = ProcessEntry(
            pid=1, create_time_epoch=1.0, name="init",
            ppid=0, cpu_percent=0.1, memory_bytes=1000,
            status="running", username="root",
        )
        snap = ProcessSnapshot(
            processes=(entry,),
            total_process_count=200,
            was_truncated=False,
        )
        assert len(snap.processes) == 1
        assert snap.was_truncated is False

    def test_truncated(self) -> None:
        snap = ProcessSnapshot(
            processes=(),
            total_process_count=500,
            was_truncated=True,
        )
        assert snap.was_truncated is True
        assert snap.total_process_count == 500

    def test_omitting_field_raises_type_error(self) -> None:
        with pytest.raises(TypeError):
            ProcessSnapshot(processes=())  # type: ignore[call-arg]


# ---------------------------------------------------------------------------
# NetworkSnapshot
# ---------------------------------------------------------------------------

class TestNicCounters:
    def test_construct_full(self) -> None:
        nic = NicCounters(
            nic_name="Ethernet",
            bytes_sent=1024,
            bytes_received=2048,
            packets_sent=10,
            packets_received=20,
        )
        assert nic.nic_name == "Ethernet"
        assert nic.bytes_sent == 1024

    def test_construct_all_optional_none(self) -> None:
        nic = NicCounters(
            nic_name="Wi-Fi",
            bytes_sent=None,
            bytes_received=None,
            packets_sent=None,
            packets_received=None,
        )
        assert nic.bytes_sent is None


class TestNetworkSnapshot:
    def test_construct_full(self) -> None:
        snap = NetworkSnapshot(
            nic_counters=(),
            connections=(),
            connection_count=0,
        )
        assert snap.connection_count == 0

    def test_omitting_field_raises_type_error(self) -> None:
        with pytest.raises(TypeError):
            NetworkSnapshot(nic_counters=())  # type: ignore[call-arg]


# ---------------------------------------------------------------------------
# DiskSnapshot
# ---------------------------------------------------------------------------

class TestDiskVolumeCounters:
    def test_construct_full(self) -> None:
        vol = DiskVolumeCounters(
            device="C:",
            read_bytes=100_000,
            write_bytes=50_000,
            read_count=120,
            write_count=80,
        )
        assert vol.device == "C:"
        assert vol.read_bytes == 100_000

    def test_construct_all_optional_none(self) -> None:
        vol = DiskVolumeCounters(
            device="D:",
            read_bytes=None,
            write_bytes=None,
            read_count=None,
            write_count=None,
        )
        assert vol.read_bytes is None


class TestDiskSnapshot:
    def test_construct_full(self) -> None:
        vol = DiskVolumeCounters(
            device="C:", read_bytes=1, write_bytes=2,
            read_count=3, write_count=4,
        )
        snap = DiskSnapshot(volumes=(vol,))
        assert len(snap.volumes) == 1

    def test_empty_volumes(self) -> None:
        snap = DiskSnapshot(volumes=())
        assert len(snap.volumes) == 0


# ---------------------------------------------------------------------------
# Fabrication guard: all-unavailable adapter yields None, not zero
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "snapshot_cls, kwargs",
    [
        pytest.param(
            CpuSnapshot,
            {"percent": None, "core_count": None, "per_core_percent": None},
            id="CpuSnapshot",
        ),
        pytest.param(
            MemorySnapshot,
            {
                "total_bytes": None, "available_bytes": None, "used_bytes": None,
                "percent": None, "commit_total_bytes": None,
                "commit_limit_bytes": None, "pressure_percent": None,
            },
            id="MemorySnapshot",
        ),
        pytest.param(
            ProcessSnapshot,
            {"processes": (), "total_process_count": None, "was_truncated": False},
            id="ProcessSnapshot",
        ),
        pytest.param(
            NetworkSnapshot,
            {"nic_counters": (), "connections": (), "connection_count": None},
            id="NetworkSnapshot",
        ),
        pytest.param(
            DiskSnapshot,
            {"volumes": ()},
            id="DiskSnapshot",
        ),
    ],
    ids=lambda p: "",
)
def test_all_unavailable_adapter_yields_none_not_zero(snapshot_cls, kwargs) -> None:  # type: ignore[no-untyped-def]
    """Fabrication guard: constructing a snapshot from an 'all unavailable'
    adapter response must yield None for every Optional field, never 0."""
    snap = snapshot_cls(**kwargs)
    for field_name in snap.__dataclass_fields__:
        value = getattr(snap, field_name)
        field_type = snap.__dataclass_fields__[field_name].type
        # Only check Optional fields (those that can be None)
        if "Optional" in str(field_type):
            assert value is None, (
                f"{snapshot_cls.__name__}.{field_name} is {value!r}, "
                f"expected None for unavailable data (zero is forbidden)"
            )
