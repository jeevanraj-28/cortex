import pytest

from cortex_v1.core.adapters import CpuSnapshot, MockSystemAdapter, PsutilSystemAdapter
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.observers.cpu import CpuObserver
from cortex_v1.core.sandbox import Capability


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def probe():
    from cortex_v1.core.capability_probe import CapabilityProbeResult
    from cortex_v1.core.contracts import CapabilityStatus
    p = CapabilityProbe()
    p._cache[Capability.SYSTEM_CPU_READ] = CapabilityProbeResult(
        capability=Capability.SYSTEM_CPU_READ,
        status=CapabilityStatus.SUPPORTED,
        mechanism="psutil",
        requires_elevation=False,
        has_elevation=True,
    )
    return p


@pytest.mark.asyncio
async def test_cpu_observer_first_sample_is_partial(probe, clock):
    adapter = PsutilSystemAdapter()
    obs = CpuObserver(probe, clock, adapter)

    # First cycle -> should be PARTIAL with percent=None
    result1 = await obs.observe_async()
    assert result1.status == ObservationStatus.PARTIAL
    assert result1.data is not None
    assert isinstance(result1.data, CpuSnapshot)
    assert result1.data.percent is None
    assert result1.quality.completeness < 1.0
    assert "percent" in result1.quality.missing_fields
    assert result1.quality.notes == "no_prior_sample"

    # Second cycle -> should be SUCCESS
    result2 = await obs.observe_async()
    assert result2.status == ObservationStatus.SUCCESS
    assert result2.data.percent is not None
    assert result2.data.percent >= 0.0
    assert result2.quality.completeness == 1.0
    assert not result2.quality.missing_fields


@pytest.mark.asyncio
async def test_cpu_observer_mock_adapter(probe, clock):
    # Using mock adapter which provides values immediately
    adapter = MockSystemAdapter(cpu_percent=42.0)
    obs = CpuObserver(probe, clock, adapter)

    result = await obs.observe_async()
    assert result.status == ObservationStatus.SUCCESS
    assert result.data.percent == 42.0
    assert result.sequence == 1


@pytest.mark.asyncio
async def test_all_unavailable_adapter_yields_none_not_zero(probe, clock):
    adapter = MockSystemAdapter()
    
    # Intentionally monkeypatch to return all Nones WITH a reason
    # (adapter must explain WHY fields are None — never silent None)
    def mock_get_cpu():
        return CpuSnapshot(percent=None, core_count=None, per_core_percent=None), "simulated_unavailable"
    
    adapter.get_cpu = mock_get_cpu
    obs = CpuObserver(probe, clock, adapter)
    
    result = await obs.observe_async()
    # reason is non-None → status is PARTIAL (not FAILED, not SUCCESS)
    assert result.status == ObservationStatus.PARTIAL
    assert result.data is not None
    assert result.data.percent is None
    assert result.data.core_count is None
    # quality.notes records the reason
    assert result.quality.notes == "simulated_unavailable"
