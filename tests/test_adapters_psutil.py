
import pytest

from cortex_v1.core.adapters import PsutilSystemAdapter
from cortex_v1.core.snapshots import (
    CpuSnapshot,
    DiskSnapshot,
    MemorySnapshot,
    NetworkSnapshot,
    ProcessSnapshot,
)


@pytest.mark.integration
def test_psutil_cpu_reader_real_interaction():
    """Verify that PsutilSystemAdapter interacts with real OS without asserting flaky values."""
    adapter = PsutilSystemAdapter()
    
    # First read should have no prior sample for rates
    snapshot1, reason1 = adapter.get_cpu()
    assert isinstance(snapshot1, CpuSnapshot)
    assert snapshot1.percent is None
    assert reason1 == "no_prior_sample"
    
    assert isinstance(snapshot1.core_count, int)
    assert snapshot1.core_count >= 1
    
    if snapshot1.per_core_percent is not None:
        assert isinstance(snapshot1.per_core_percent, tuple)
        assert len(snapshot1.per_core_percent) == snapshot1.core_count
        
    # Second read should now have a baseline
    import time
    time.sleep(0.1)  # small wait to let CPU time tick
    
    snapshot2, reason2 = adapter.get_cpu()
    assert isinstance(snapshot2, CpuSnapshot)
    assert reason2 is None
    
    assert isinstance(snapshot2.percent, float)
    assert 0.0 <= snapshot2.percent <= 100.0


@pytest.mark.integration
def test_psutil_memory_reader_real_interaction():
    adapter = PsutilSystemAdapter()
    snapshot, reason = adapter.get_memory()

    assert isinstance(snapshot, MemorySnapshot)
    assert snapshot.total_bytes is not None and snapshot.total_bytes > 0
    assert snapshot.available_bytes is not None and snapshot.available_bytes >= 0
    assert snapshot.used_bytes is not None and snapshot.used_bytes >= 0
    assert snapshot.percent is not None and 0.0 <= snapshot.percent <= 100.0


@pytest.mark.integration
def test_psutil_process_reader_real_interaction():
    adapter = PsutilSystemAdapter()
    snapshot, reason = adapter.get_processes()

    assert isinstance(snapshot, ProcessSnapshot)
    assert snapshot.total_process_count is not None and snapshot.total_process_count > 0
    assert len(snapshot.processes) > 0
    for p in snapshot.processes:
        assert isinstance(p.pid, int)


@pytest.mark.integration
def test_psutil_network_reader_real_interaction():
    adapter = PsutilSystemAdapter()
    snapshot, reason = adapter.get_network()

    assert isinstance(snapshot, NetworkSnapshot)
    assert isinstance(snapshot.nic_counters, tuple)
    for nic in snapshot.nic_counters:
        assert isinstance(nic.nic_name, str)
        if nic.bytes_sent is not None:
            assert nic.bytes_sent >= 0
        if nic.bytes_received is not None:
            assert nic.bytes_received >= 0


@pytest.mark.integration
def test_psutil_disk_reader_real_interaction():
    adapter = PsutilSystemAdapter()
    snapshot, reason = adapter.get_disk()

    assert isinstance(snapshot, DiskSnapshot)
    assert isinstance(snapshot.volumes, tuple)
    for vol in snapshot.volumes:
        assert isinstance(vol.device, str)
        if vol.read_bytes is not None:
            assert vol.read_bytes >= 0
        if vol.write_bytes is not None:
            assert vol.write_bytes >= 0
