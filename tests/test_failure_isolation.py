import asyncio
from typing import Any

import pytest

from cortex_v1.core.adapters import MockSystemAdapter
from cortex_v1.core.adapters.errors import MeasurementFailedError
from cortex_v1.core.capability_probe import CapabilityProbe, CapabilityProbeResult
from cortex_v1.core.clock import DeterministicRandom, ManualClock
from cortex_v1.core.contracts import CapabilityStatus
from cortex_v1.core.observers import (
    CpuObserver,
    DiskObserver,
    MemoryObserver,
    NetworkObserver,
    ProcessObserver,
)
from cortex_v1.core.sandbox import Capability
from cortex_v1.core.scheduler import ObservationScheduler


class BrokenNetworkAdapter(MockSystemAdapter):
    """Adapter where network always raises MeasurementFailedError."""

    def get_network(self) -> tuple[Any, str | None]:
        raise MeasurementFailedError("Network interface crashed", "net_crash")


@pytest.mark.asyncio
async def test_failure_isolation_network_fails_others_continue():
    """Verify that when network observer fails repeatedly for N virtual minutes,
    the other four observers continue running their normal cadence without disruption,
    and network backoff remains capped at 30s."""
    clock = ManualClock(start_monotonic=1000.0)
    rng = DeterministicRandom(fixed_ratio=0.5)
    probe = CapabilityProbe()

    for cap in [
        Capability.SYSTEM_CPU_READ,
        Capability.SYSTEM_MEMORY_READ,
        Capability.SYSTEM_PROCESS_READ,
        Capability.SYSTEM_NETWORK_READ,
        Capability.SYSTEM_DISK_READ,
    ]:
        probe._cache[cap] = CapabilityProbeResult(
            capability=cap,
            status=CapabilityStatus.SUPPORTED,
            mechanism="mock",
            requires_elevation=False,
            has_elevation=True,
        )

    adapter = BrokenNetworkAdapter()
    scheduler = ObservationScheduler(
        clock=clock,
        random_gen=rng,
    )

    cpu_obs = CpuObserver(probe, clock, adapter)
    mem_obs = MemoryObserver(probe, clock, adapter)
    proc_obs = ProcessObserver(probe, clock, adapter)
    net_obs = NetworkObserver(probe, clock, adapter)
    disk_obs = DiskObserver(probe, clock, adapter)

    for obs in [cpu_obs, mem_obs, proc_obs, net_obs, disk_obs]:
        scheduler.register(obs, interval_seconds=1.0, attempt_timeout_seconds=5.0)

    # Start scheduler loop
    loop_task = asyncio.create_task(scheduler.start())

    # Advance virtual time by 60 seconds (1 virtual minute)
    for _ in range(60):
        clock.advance(1.0)
        await asyncio.sleep(0.005)

    # Stop scheduler
    await scheduler.stop()
    await loop_task

    # Check that the four healthy observers produced expected sequence counts
    assert cpu_obs._sequence >= 40
    assert mem_obs._sequence >= 40
    assert proc_obs._sequence >= 40
    assert disk_obs._sequence >= 40

    # Check network health: backed off and interval capped at 30s
    net_health = scheduler.health("network")
    assert net_health is not None
    assert net_health.consecutive_failures > 0
    assert net_health.is_backing_off is True
    assert net_health.current_interval_seconds <= 30.0
