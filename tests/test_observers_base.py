import asyncio
from typing import Any

import pytest

from cortex_v1.core.adapters.errors import (
    CapabilityUnavailableError,
    MeasurementFailedError,
    MeasurementTimeoutError,
)
from cortex_v1.core.capability_probe import CapabilityProbe, CapabilityProbeResult
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationStatus,
)
from cortex_v1.core.observers.base import BaseObserver
from cortex_v1.core.sandbox import Capability


class DummyObserver(BaseObserver):
    def __init__(self, probe: CapabilityProbe, clock: ManualClock):
        super().__init__(
            name="dummy",
            version="1.0.0",
            capability=Capability.SYSTEM_CPU_READ,
            probe=probe,
            clock=clock,
        )
        self.should_raise: Exception | None = None
        self.mock_data: Any = None
        self.mock_reason: str | None = None
        self.measure_calls = 0
        self.delay = 0.0

    def _measure(self) -> tuple[Any, str | None]:
        self.measure_calls += 1
        if self.delay > 0:
            import time
            time.sleep(self.delay)  # block thread
        if self.should_raise:
            raise self.should_raise
        return self.mock_data, self.mock_reason


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def probe():
    return CapabilityProbe()


@pytest.mark.asyncio
async def test_unsupported_capability_at_runtime_is_loud_failure(clock, probe):
    # Setup probe to return UNSUPPORTED
    probe._cache[Capability.SYSTEM_CPU_READ] = CapabilityProbeResult(
        capability=Capability.SYSTEM_CPU_READ,
        status=CapabilityStatus.UNSUPPORTED,
        mechanism="none",
        requires_elevation=False,
        has_elevation=True,
        reason="not on this OS"
    )
    
    obs = DummyObserver(probe, clock)
    result = await obs.observe_async()
    
    assert result.status == ObservationStatus.FAILED
    assert result.error_code == "scheduled_unsupported_capability"
    assert result.data is None
    assert result.sequence == 1


@pytest.mark.asyncio
async def test_sequence_consumed_on_failure(clock, probe):
    probe._cache[Capability.SYSTEM_CPU_READ] = CapabilityProbeResult(
        capability=Capability.SYSTEM_CPU_READ,
        status=CapabilityStatus.SUPPORTED,
        mechanism="dummy",
        requires_elevation=False,
        has_elevation=True,
    )
    obs = DummyObserver(probe, clock)
    obs.should_raise = MeasurementFailedError("boom", "backend_boom")
    
    result = await obs.observe_async()
    assert result.status == ObservationStatus.FAILED
    assert result.sequence == 1
    
    result2 = await obs.observe_async()
    assert result2.status == ObservationStatus.FAILED
    assert result2.sequence == 2


@pytest.mark.asyncio
async def test_sequence_consumed_on_unavailable(clock, probe):
    probe._cache[Capability.SYSTEM_CPU_READ] = CapabilityProbeResult(
        capability=Capability.SYSTEM_CPU_READ,
        status=CapabilityStatus.UNAVAILABLE,
        mechanism="dummy",
        requires_elevation=True,
        has_elevation=False,
        reason="need admin"
    )
    obs = DummyObserver(probe, clock)
    
    result = await obs.observe_async()
    assert result.status == ObservationStatus.UNAVAILABLE
    assert result.sequence == 1
    assert obs.measure_calls == 0  # Did not even try to measure
    
    result2 = await obs.observe_async()
    assert result2.status == ObservationStatus.UNAVAILABLE
    assert result2.sequence == 2


@pytest.mark.asyncio
async def test_two_observer_instances_have_independent_sequences(clock, probe):
    probe._cache[Capability.SYSTEM_CPU_READ] = CapabilityProbeResult(
        capability=Capability.SYSTEM_CPU_READ,
        status=CapabilityStatus.SUPPORTED,
        mechanism="dummy",
        requires_elevation=False,
        has_elevation=True,
    )
    obs1 = DummyObserver(probe, clock)
    obs2 = DummyObserver(probe, clock)
    
    # Give obs1 some data so it succeeds
    from dataclasses import dataclass
    @dataclass(frozen=True, slots=True)
    class DummyData:
        field: str
    
    obs1.mock_data = DummyData(field="ok")
    obs2.mock_data = DummyData(field="ok")
    
    res1 = await obs1.observe_async()
    assert res1.sequence == 1
    
    res1_b = await obs1.observe_async()
    assert res1_b.sequence == 2
    
    res2 = await obs2.observe_async()
    assert res2.sequence == 1  # completely independent


@pytest.mark.asyncio
async def test_sequence_is_consumed_even_when_timeout_occurs(clock, probe):
    """Verify sequence increments before timeout fires.

    Note: ManualClock.timeout only cancels tasks when advance() is called
    (virtual time). To test a real timeout, we use asyncio.wait_for directly,
    which operates on real wall-clock time. The thread delay keeps the coroutine
    running long enough for wait_for to time out.
    """
    probe._cache[Capability.SYSTEM_CPU_READ] = CapabilityProbeResult(
        capability=Capability.SYSTEM_CPU_READ,
        status=CapabilityStatus.SUPPORTED,
        mechanism="dummy",
        requires_elevation=False,
        has_elevation=True,
    )
    obs = DummyObserver(probe, clock)
    # Thread will sleep 0.5s — well past the 0.05s wait_for timeout
    obs.delay = 0.5
    
    with pytest.raises((asyncio.TimeoutError, TimeoutError)):
        await asyncio.wait_for(obs.observe_async(), timeout=0.05)
    
    # Even though the coroutine was cancelled, sequence must have been consumed
    # at the entry point (before to_thread was awaited)
    assert obs._sequence == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("exception_cls, expected_status", [
    (CapabilityUnavailableError("denied", "access_denied"), ObservationStatus.UNAVAILABLE),
    (MeasurementFailedError("boom", "backend_boom"), ObservationStatus.FAILED),
    (MeasurementTimeoutError("timeout"), ObservationStatus.TIMED_OUT),
    (RuntimeError("raw python error"), ObservationStatus.FAILED),
])
async def test_exception_resilience_and_data_is_none(clock, probe, exception_cls, expected_status):
    probe._cache[Capability.SYSTEM_CPU_READ] = CapabilityProbeResult(
        capability=Capability.SYSTEM_CPU_READ,
        status=CapabilityStatus.SUPPORTED,
        mechanism="dummy",
        requires_elevation=False,
        has_elevation=True,
    )
    obs = DummyObserver(probe, clock)
    obs.should_raise = exception_cls
    
    result = await obs.observe_async()
    assert result.status == expected_status
    assert result.data is None
    # For FAILED/TIMED_OUT, error_code must be populated (invariant tested elsewhere but we verify it's resilient)
    if expected_status in {ObservationStatus.FAILED, ObservationStatus.TIMED_OUT}:
        assert result.error_code is not None
