import pytest

from cortex_v1.core.adapters import (
    CapabilityAwareAdapter,
    CpuSnapshot,
    MemorySnapshot,
    MockSystemAdapter,
    NetworkSnapshot,
    ProcessSnapshot,
    PsutilSystemAdapter,
)
from cortex_v1.core.sandbox import Capability, CapabilitySandbox


def test_mock_system_adapter():
    adapter = MockSystemAdapter(cpu_percent=60.0, memory_percent=40.0)

    cpu, cpu_reason = adapter.get_cpu()
    assert isinstance(cpu, CpuSnapshot)
    assert cpu.percent == 60.0
    assert cpu.core_count == 8
    assert cpu.per_core_percent is None

    mem, mem_reason = adapter.get_memory()
    assert isinstance(mem, MemorySnapshot)
    assert mem.percent == 40.0
    assert mem.total_bytes == 16384 * 1024 * 1024

    procs, proc_reason = adapter.get_processes()
    assert procs.total_process_count >= 2
    assert any(p.name == "cortex_daemon.exe" for p in procs.processes)

    net, net_reason = adapter.get_network()
    assert isinstance(net, NetworkSnapshot)
    assert net.nic_counters[0].bytes_sent > 0

    assert adapter.get_uptime() == 86400.0
    assert adapter.get_time() is not None


def test_psutil_system_adapter_instantiation():
    # Structural validity test
    adapter = PsutilSystemAdapter()
    assert adapter.get_time() is not None
    
    cpu, _ = adapter.get_cpu()
    assert isinstance(cpu, CpuSnapshot)
    mem, _ = adapter.get_memory()
    assert isinstance(mem, MemorySnapshot)
    procs, _ = adapter.get_processes()
    assert isinstance(procs, ProcessSnapshot)
    net, _ = adapter.get_network()
    assert isinstance(net, NetworkSnapshot)


def test_capability_aware_adapter_enforcement():
    raw_adapter = MockSystemAdapter()

    # Grant only CPU and Info read
    sandbox = CapabilitySandbox(
        module_name="cpu_observer",
        granted=[Capability.SYSTEM_CPU_READ, Capability.SYSTEM_INFO_READ],
    )
    secured_adapter = CapabilityAwareAdapter(raw_adapter, sandbox)

    # Authorized operations succeed
    cpu, _ = secured_adapter.get_cpu()
    assert cpu.percent == 42.0
    assert secured_adapter.get_uptime() == 86400.0

    # Unauthorized operations are blocked by application-level boundary
    with pytest.raises(PermissionError, match="system.memory.read"):
        secured_adapter.get_memory()

    with pytest.raises(PermissionError, match="system.process.read"):
        secured_adapter.get_processes()

    with pytest.raises(PermissionError, match="system.network.read"):
        secured_adapter.get_network()
