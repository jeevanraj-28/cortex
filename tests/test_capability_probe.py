"""Tests for CapabilityProbe.

Verifies:
- Every member of the Capability enum has a probe outcome (no unprobed members).
- Elevation status is correctly checked and recorded.
- UNSUPPORTED (should_schedule=False) and UNAVAILABLE (should_schedule=True)
  are distinguishable and tested separately.
- Effective configuration formatting.
"""

from __future__ import annotations

from cortex_v1.core.capability_probe import CapabilityProbe, CapabilityProbeResult
from cortex_v1.core.contracts import CapabilityStatus
from cortex_v1.core.sandbox import Capability


def test_every_capability_member_has_probe_outcome() -> None:
    """Guard: every member of the Capability enum MUST have a probe outcome.

    If a new capability is added to the enum without updating the probe,
    this test will catch it.
    """
    probe = CapabilityProbe()
    results = probe.probe_all()

    for cap in Capability:
        assert cap in results, f"Capability {cap} was not probed by CapabilityProbe"
        result = results[cap]
        assert isinstance(result, CapabilityProbeResult)
        assert result.capability == cap
        assert isinstance(result.status, CapabilityStatus)
        assert len(result.mechanism) > 0


def test_elevation_checker_injection() -> None:
    """Elevation status should reflect the injected elevation checker."""
    probe_admin = CapabilityProbe(elevation_checker=lambda: True)
    results_admin = probe_admin.probe_all()
    assert all(r.has_elevation is True for r in results_admin.values())

    probe_standard = CapabilityProbe(elevation_checker=lambda: False)
    results_standard = probe_standard.probe_all()
    assert all(r.has_elevation is False for r in results_standard.values())


def test_distinguish_unsupported_vs_unavailable() -> None:
    """UNSUPPORTED and UNAVAILABLE are distinct states with different scheduling behavior.

    - UNSUPPORTED: should_schedule is False (never run on this platform).
    - UNAVAILABLE: should_schedule is True (scheduled, returns UNAVAILABLE, re-probes).
    """
    custom_probers = {
        Capability.SYSTEM_CPU_READ: lambda admin: CapabilityProbeResult(
            capability=Capability.SYSTEM_CPU_READ,
            status=CapabilityStatus.UNSUPPORTED,
            mechanism="none",
            reason="Platform lacks CPU performance counters",
        ),
        Capability.SYSTEM_MEMORY_READ: lambda admin: CapabilityProbeResult(
            capability=Capability.SYSTEM_MEMORY_READ,
            status=CapabilityStatus.UNAVAILABLE,
            mechanism="psutil.virtual_memory",
            reason="Memory counter temporarily locked",
        ),
        Capability.SYSTEM_DISK_READ: lambda admin: CapabilityProbeResult(
            capability=Capability.SYSTEM_DISK_READ,
            status=CapabilityStatus.FAILED,
            mechanism="psutil.disk_io_counters",
            reason="Driver communication error",
        ),
    }

    probe = CapabilityProbe(custom_probers=custom_probers)
    results = probe.probe_all()

    cpu_res = results[Capability.SYSTEM_CPU_READ]
    assert cpu_res.status == CapabilityStatus.UNSUPPORTED
    assert cpu_res.should_schedule is False
    assert cpu_res.is_operable is False

    mem_res = results[Capability.SYSTEM_MEMORY_READ]
    assert mem_res.status == CapabilityStatus.UNAVAILABLE
    assert mem_res.should_schedule is True  # Still scheduled to attempt re-probing
    assert mem_res.is_operable is False

    disk_res = results[Capability.SYSTEM_DISK_READ]
    assert disk_res.status == CapabilityStatus.FAILED
    assert disk_res.should_schedule is True
    assert disk_res.is_operable is False


def test_caching_and_get_result() -> None:
    """get_result should cache results on first access."""
    probe = CapabilityProbe(elevation_checker=lambda: False)
    assert len(probe.cached_results) == 0

    res = probe.get_result(Capability.SYSTEM_CPU_READ)
    assert isinstance(res, CapabilityProbeResult)
    assert Capability.SYSTEM_CPU_READ in probe.cached_results


def test_format_effective_config() -> None:
    """Effective config table contains all capabilities and their statuses."""
    probe = CapabilityProbe(elevation_checker=lambda: True)
    output = probe.format_effective_config()

    assert "Effective Capability Configuration" in output
    for cap in Capability:
        assert cap.value in output
