
import pytest

from cortex_v1.core.adapters import (
    CpuSnapshot,
    DiskSnapshot,
    MemorySnapshot,
    NetworkSnapshot,
    ProcessSnapshot,
)
from cortex_v1.core.capability_probe import CapabilityProbe, CapabilityProbeResult
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import CapabilityStatus, ObservationStatus
from cortex_v1.core.observers import (
    CpuObserver,
    MemoryObserver,
    NetworkObserver,
    ProcessObserver,
)
from cortex_v1.core.sandbox import Capability


class AllUnavailableAdapter:
    """Mock adapter where every metric query yields Nones with reasons."""

    def get_cpu(self) -> tuple[CpuSnapshot, str]:
        return CpuSnapshot(percent=None, core_count=None, per_core_percent=None), "unmeasurable"

    def get_memory(self) -> tuple[MemorySnapshot, str]:
        return MemorySnapshot(
            total_bytes=None,
            available_bytes=None,
            used_bytes=None,
            percent=None,
            commit_total_bytes=None,
            commit_limit_bytes=None,
            pressure_percent=None,
        ), "unmeasurable"

    def get_processes(self, include_command_line: bool = False) -> tuple[ProcessSnapshot, str]:
        return ProcessSnapshot(
            processes=(),
            total_process_count=None,
            was_truncated=False,
        ), "unmeasurable"

    def get_network(self) -> tuple[NetworkSnapshot, str]:
        return NetworkSnapshot(
            nic_counters=(),
            connections=(),
            connection_count=None,
        ), "unmeasurable"

    def get_disk(self) -> tuple[DiskSnapshot, str]:
        return DiskSnapshot(
            volumes=(),
        ), "unmeasurable"


@pytest.fixture
def probe():
    p = CapabilityProbe()
    for cap in Capability:
        p._cache[cap] = CapabilityProbeResult(
            capability=cap,
            status=CapabilityStatus.SUPPORTED,
            mechanism="all_unavailable_mock",
            requires_elevation=False,
            has_elevation=True,
        )
    return p


@pytest.fixture
def clock():
    return ManualClock()


@pytest.mark.asyncio
async def test_fabrication_guard_cpu(probe, clock):
    adapter = AllUnavailableAdapter()
    obs = CpuObserver(probe, clock, adapter)
    result = await obs.observe_async()
    assert result.status == ObservationStatus.PARTIAL
    assert result.data is not None
    assert result.data.percent is None
    assert result.data.core_count is None
    assert result.data.per_core_percent is None


@pytest.mark.asyncio
async def test_fabrication_guard_memory(probe, clock):
    adapter = AllUnavailableAdapter()
    obs = MemoryObserver(probe, clock, adapter)
    result = await obs.observe_async()
    assert result.status == ObservationStatus.PARTIAL
    assert result.data is not None
    assert result.data.total_bytes is None
    assert result.data.available_bytes is None
    assert result.data.used_bytes is None
    assert result.data.percent is None
    assert result.data.commit_total_bytes is None
    assert result.data.commit_limit_bytes is None
    assert result.data.pressure_percent is None


@pytest.mark.asyncio
async def test_fabrication_guard_process(probe, clock):
    adapter = AllUnavailableAdapter()
    obs = ProcessObserver(probe, clock, adapter)
    result = await obs.observe_async()
    assert result.status == ObservationStatus.PARTIAL
    assert result.data is not None
    assert result.data.total_process_count is None
    assert len(result.data.processes) == 0


@pytest.mark.asyncio
async def test_fabrication_guard_network(probe, clock):
    adapter = AllUnavailableAdapter()
    obs = NetworkObserver(probe, clock, adapter)
    result = await obs.observe_async()
    assert result.status == ObservationStatus.PARTIAL
    assert result.data is not None
    assert result.data.connection_count is None
    assert len(result.data.nic_counters) == 0
    assert len(result.data.connections) == 0
