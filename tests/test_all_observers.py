import pytest

from cortex_v1.core.adapters import (
    DiskSnapshot,
    MemorySnapshot,
    MockSystemAdapter,
    NetworkSnapshot,
    ProcessSnapshot,
)
from cortex_v1.core.capability_probe import CapabilityProbe, CapabilityProbeResult
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import CapabilityStatus, ObservationStatus
from cortex_v1.core.observers.disk import DiskObserver
from cortex_v1.core.observers.memory import MemoryObserver
from cortex_v1.core.observers.network import NetworkObserver
from cortex_v1.core.observers.process import ProcessObserver
from cortex_v1.core.sandbox import Capability


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def probe():
    p = CapabilityProbe()
    for cap in [
        Capability.SYSTEM_CPU_READ,
        Capability.SYSTEM_MEMORY_READ,
        Capability.SYSTEM_PROCESS_READ,
        Capability.SYSTEM_NETWORK_READ,
        Capability.SYSTEM_DISK_READ,
    ]:
        p._cache[cap] = CapabilityProbeResult(
            capability=cap,
            status=CapabilityStatus.SUPPORTED,
            mechanism="psutil",
            requires_elevation=False,
            has_elevation=True,
        )
    return p


@pytest.mark.asyncio
async def test_memory_observer_mock(probe, clock):
    adapter = MockSystemAdapter(memory_percent=50.0)
    obs = MemoryObserver(probe, clock, adapter)
    result = await obs.observe_async()

    assert result.status == ObservationStatus.SUCCESS
    assert isinstance(result.data, MemorySnapshot)
    assert result.data.percent == 50.0
    assert result.quality.completeness == 1.0
    assert result.sequence == 1


@pytest.mark.asyncio
async def test_process_observer_mock(probe, clock):
    adapter = MockSystemAdapter()
    obs = ProcessObserver(probe, clock, adapter)
    result = await obs.observe_async()

    assert result.status == ObservationStatus.SUCCESS
    assert isinstance(result.data, ProcessSnapshot)
    assert result.data.total_process_count >= 2
    assert result.quality.completeness == 1.0
    assert result.sequence == 1


@pytest.mark.asyncio
async def test_network_observer_mock(probe, clock):
    adapter = MockSystemAdapter()
    obs = NetworkObserver(probe, clock, adapter)
    result = await obs.observe_async()

    assert result.status == ObservationStatus.SUCCESS
    assert isinstance(result.data, NetworkSnapshot)
    assert len(result.data.nic_counters) > 0
    assert result.quality.completeness == 1.0
    assert result.sequence == 1


@pytest.mark.asyncio
async def test_disk_observer_mock(probe, clock):
    adapter = MockSystemAdapter()
    obs = DiskObserver(probe, clock, adapter)
    result = await obs.observe_async()

    assert result.status == ObservationStatus.SUCCESS
    assert isinstance(result.data, DiskSnapshot)
    assert result.quality.completeness == 1.0
    assert result.sequence == 1


@pytest.mark.parametrize("observer_cls, cap", [
    (MemoryObserver, Capability.SYSTEM_MEMORY_READ),
    (ProcessObserver, Capability.SYSTEM_PROCESS_READ),
    (NetworkObserver, Capability.SYSTEM_NETWORK_READ),
    (DiskObserver, Capability.SYSTEM_DISK_READ),
])
@pytest.mark.asyncio
async def test_observers_unavailable_gating(clock, observer_cls, cap):
    probe = CapabilityProbe()
    probe._cache[cap] = CapabilityProbeResult(
        capability=cap,
        status=CapabilityStatus.UNAVAILABLE,
        mechanism="psutil",
        requires_elevation=True,
        has_elevation=False,
        reason="elevation required",
    )
    adapter = MockSystemAdapter()
    obs = observer_cls(probe, clock, adapter)
    result = await obs.observe_async()

    assert result.status == ObservationStatus.UNAVAILABLE
    assert result.data is None
    assert result.quality.completeness == 0.0
    assert result.quality.notes == "elevation required"
    assert result.sequence == 1
