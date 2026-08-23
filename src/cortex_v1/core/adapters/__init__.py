from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Protocol

from cortex_v1.core.adapters.self_metrics import (
    MockSelfMetricsReader as MockSelfMetricsReader,
)
from cortex_v1.core.adapters.self_metrics import (
    PsutilSelfMetricsReader as PsutilSelfMetricsReader,
)
from cortex_v1.core.adapters.self_metrics import (
    SelfMetricsReader as SelfMetricsReader,
)
from cortex_v1.core.sandbox import Capability, CapabilitySandbox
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

# ---- Segregated Reader Protocols ----


class CpuReader(Protocol):
    """Independent reader interface for CPU metrics."""
    def get_cpu(self) -> tuple[CpuSnapshot, str | None]:
        ...


class MemoryReader(Protocol):
    """Independent reader interface for Memory metrics."""
    def get_memory(self) -> tuple[MemorySnapshot, str | None]:
        ...


class ProcessReader(Protocol):
    """Independent reader interface for Process inspection."""
    def get_processes(self, include_command_line: bool = False) -> tuple[ProcessSnapshot, str | None]:
        ...


class NetworkReader(Protocol):
    """Independent reader interface for Network metrics."""
    def get_network(self) -> tuple[NetworkSnapshot, str | None]:
        ...


class SystemInfoReader(Protocol):
    """Independent reader interface for System Info and Clock."""
    def get_uptime(self) -> float:
        ...

    def get_time(self) -> datetime:
        ...


class DiskReader(Protocol):
    """Independent reader interface for Disk I/O metrics."""
    def get_disk(self) -> tuple[DiskSnapshot, str | None]:
        ...


# ---- Composite System Adapter Abstract Base Class ----

class SystemAdapter(
    CpuReader,
    MemoryReader,
    ProcessReader,
    NetworkReader,
    DiskReader,
    SystemInfoReader,
    ABC,
):
    """Composite system adapter interface.

    Combines independent reader interfaces into a unified abstraction.
    Concrete OS-specific implementations isolate all system calls.
    """

    @abstractmethod
    def get_cpu(self) -> tuple[CpuSnapshot, str | None]:
        raise NotImplementedError

    @abstractmethod
    def get_memory(self) -> tuple[MemorySnapshot, str | None]:
        raise NotImplementedError

    @abstractmethod
    def get_processes(self, include_command_line: bool = False) -> tuple[ProcessSnapshot, str | None]:
        raise NotImplementedError

    @abstractmethod
    def get_network(self) -> tuple[NetworkSnapshot, str | None]:
        raise NotImplementedError

    @abstractmethod
    def get_uptime(self) -> float:
        raise NotImplementedError

    @abstractmethod
    def get_time(self) -> datetime:
        raise NotImplementedError

    @abstractmethod
    def get_disk(self) -> tuple[DiskSnapshot, str | None]:
        raise NotImplementedError


# ---- Capability-Enforcing Adapter Wrapper ----

class CapabilityAwareAdapter(SystemAdapter):
    """Wraps a SystemAdapter with explicit capability enforcement.

    Ensures that caller cannot access subsystem metrics without
    holding the corresponding Capability in their CapabilitySandbox.
    """

    def __init__(self, adapter: SystemAdapter, sandbox: CapabilitySandbox) -> None:
        self._adapter = adapter
        self._sandbox = sandbox

    @property
    def sandbox(self) -> CapabilitySandbox:
        return self._sandbox

    @property
    def underlying_adapter(self) -> SystemAdapter:
        return self._adapter

    def get_cpu(self) -> tuple[CpuSnapshot, str | None]:
        self._sandbox.assert_capability(Capability.SYSTEM_CPU_READ, "get_cpu")
        return self._adapter.get_cpu()

    def get_memory(self) -> tuple[MemorySnapshot, str | None]:
        self._sandbox.assert_capability(Capability.SYSTEM_MEMORY_READ, "get_memory")
        return self._adapter.get_memory()

    def get_processes(self, include_command_line: bool = False) -> tuple[ProcessSnapshot, str | None]:
        self._sandbox.assert_capability(Capability.SYSTEM_PROCESS_READ, "get_processes")
        return self._adapter.get_processes(include_command_line=include_command_line)

    def get_network(self) -> tuple[NetworkSnapshot, str | None]:
        self._sandbox.assert_capability(Capability.SYSTEM_NETWORK_READ, "get_network")
        return self._adapter.get_network()

    def get_uptime(self) -> float:
        self._sandbox.assert_capability(Capability.SYSTEM_INFO_READ, "get_uptime")
        return self._adapter.get_uptime()

    def get_time(self) -> datetime:
        self._sandbox.assert_capability(Capability.SYSTEM_INFO_READ, "get_time")
        return self._adapter.get_time()

    def get_disk(self) -> tuple[DiskSnapshot, str | None]:
        self._sandbox.assert_capability(Capability.SYSTEM_DISK_READ, "get_disk")
        return self._adapter.get_disk()


# ---- Concrete Implementations ----

class PsutilSystemAdapter(SystemAdapter):
    """psutil-based system adapter structure.

    Fulfills the complete SystemAdapter interface. Concrete OS metric
    collection uses psutil under the hood. Maintains instance state for deltas.
    """

    def __init__(self) -> None:
        self._last_cpu_times = None

    def get_cpu(self) -> tuple[CpuSnapshot, str | None]:
        import psutil

        from cortex_v1.core.adapters.errors import MeasurementFailedError
        
        try:
            current_times = psutil.cpu_times()
            core_count = psutil.cpu_count(logical=True)
            per_core = None 

            if self._last_cpu_times is None:
                self._last_cpu_times = current_times
                return CpuSnapshot(
                    percent=None,
                    core_count=core_count,
                    per_core_percent=per_core,
                ), "no_prior_sample"

            # Compute delta
            delta_user = current_times.user - self._last_cpu_times.user
            delta_system = current_times.system - self._last_cpu_times.system
            delta_idle = current_times.idle - self._last_cpu_times.idle
            
            total_delta = delta_user + delta_system + delta_idle
            if total_delta > 0:
                percent = ((total_delta - delta_idle) / total_delta) * 100.0
            else:
                percent = 0.0

            self._last_cpu_times = current_times

            return CpuSnapshot(
                percent=percent,
                core_count=core_count,
                per_core_percent=per_core,
            ), None
        except Exception as e:
            raise MeasurementFailedError(f"psutil failed to read CPU: {e}", "psutil_cpu_error")

    def get_memory(self) -> tuple[MemorySnapshot, str | None]:
        import psutil

        from cortex_v1.core.adapters.errors import MeasurementFailedError
        try:
            vm = psutil.virtual_memory()
            total_bytes = vm.total
            available_bytes = vm.available
            used_bytes = total_bytes - available_bytes
            percent = (used_bytes / total_bytes) * 100.0 if total_bytes > 0 else 0.0
            
            commit_total = None
            commit_limit = None
            pressure = None
            
            try:
                sm = psutil.swap_memory()
                commit_limit = total_bytes + sm.total
                commit_total = used_bytes + sm.used
                if commit_limit > 0:
                    pressure = (commit_total / commit_limit) * 100.0
            except Exception:
                pass
                
            return MemorySnapshot(
                total_bytes=total_bytes,
                available_bytes=available_bytes,
                used_bytes=used_bytes,
                percent=percent,
                commit_total_bytes=commit_total,
                commit_limit_bytes=commit_limit,
                pressure_percent=pressure,
            ), None
        except Exception as e:
            raise MeasurementFailedError(f"psutil failed to read memory: {e}", "psutil_memory_error")

    def get_processes(self, include_command_line: bool = False) -> tuple[ProcessSnapshot, str | None]:
        import psutil

        from cortex_v1.core.adapters.errors import MeasurementFailedError
        try:
            entries: list[ProcessEntry] = []
            total_count = 0
            process_cap = 500
            was_truncated = False
            
            for p in psutil.process_iter(['pid', 'name', 'username', 'cpu_percent', 'memory_info', 'status', 'create_time', 'ppid']):
                total_count += 1
                if len(entries) >= process_cap:
                    was_truncated = True
                    continue
                try:
                    info = p.info
                    pid = info['pid']
                    name = info.get('name')
                    username = info.get('username')
                    cpu_pct = info.get('cpu_percent')
                    mem_info = info.get('memory_info')
                    mem_bytes = mem_info.rss if mem_info else None
                    status = info.get('status')
                    create_time = info.get('create_time')
                    ppid = info.get('ppid')
                    
                    entries.append(ProcessEntry(
                        pid=pid,
                        create_time_epoch=create_time,
                        name=name,
                        ppid=ppid,
                        cpu_percent=cpu_pct,
                        memory_bytes=mem_bytes,
                        status=status,
                        username=username,
                    ))
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue

            return ProcessSnapshot(
                processes=tuple(entries),
                total_process_count=total_count,
                was_truncated=was_truncated,
            ), None
        except Exception as e:
            raise MeasurementFailedError(f"psutil failed to read processes: {e}", "psutil_process_error")

    def get_network(self) -> tuple[NetworkSnapshot, str | None]:
        import psutil

        from cortex_v1.core.adapters.errors import MeasurementFailedError
        try:
            nic_entries: list[NicCounters] = []
            io_counters = psutil.net_io_counters(pernic=True)
            if io_counters:
                for nic_name, counters in io_counters.items():
                    nic_entries.append(NicCounters(
                        nic_name=nic_name,
                        bytes_sent=counters.bytes_sent,
                        bytes_received=counters.bytes_recv,
                        packets_sent=counters.packets_sent,
                        packets_received=counters.packets_recv,
                    ))
            
            conn_entries: list[ConnectionInfo] = []
            conn_count = None
            try:
                conns = psutil.net_connections(kind='inet')
                conn_count = len(conns)
                for c in conns[:100]:
                    laddr = f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else None
                    raddr = f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else None
                    conn_entries.append(ConnectionInfo(
                        family=str(c.family.name) if hasattr(c.family, 'name') else str(c.family),
                        conn_type=str(c.type.name) if hasattr(c.type, 'name') else str(c.type),
                        local_addr=laddr,
                        remote_addr=raddr,
                        status=c.status,
                        pid=c.pid,
                    ))
            except (psutil.AccessDenied, Exception):
                pass
                
            return NetworkSnapshot(
                nic_counters=tuple(nic_entries),
                connections=tuple(conn_entries),
                connection_count=conn_count,
            ), None
        except Exception as e:
            raise MeasurementFailedError(f"psutil failed to read network: {e}", "psutil_network_error")

    def get_uptime(self) -> float:
        if sys.platform == "win32":
            try:
                import ctypes
                tick_count = ctypes.windll.kernel32.GetTickCount64()
                return float(tick_count / 1000.0)
            except Exception:
                return 0.0
        return 0.0

    def get_time(self) -> datetime:
        return datetime.now(UTC)

    def get_disk(self) -> tuple[DiskSnapshot, str | None]:
        import psutil

        from cortex_v1.core.adapters.errors import MeasurementFailedError
        try:
            volume_entries: list[DiskVolumeCounters] = []
            disk_counters = psutil.disk_io_counters(perdisk=True)
            if disk_counters:
                for dev, counters in disk_counters.items():
                    volume_entries.append(DiskVolumeCounters(
                        device=dev,
                        read_bytes=counters.read_bytes,
                        write_bytes=counters.write_bytes,
                        read_count=counters.read_count,
                        write_count=counters.write_count,
                    ))
            return DiskSnapshot(
                volumes=tuple(volume_entries),
            ), None
        except Exception as e:
            raise MeasurementFailedError(f"psutil failed to read disk: {e}", "psutil_disk_error")


class MockSystemAdapter(SystemAdapter):
    """Deterministic, pure-Python mock system adapter for tests."""

    def __init__(
        self,
        cpu_percent: float = 42.0,
        cpu_count: int = 8,
        memory_total_mb: float = 16384.0,
        memory_percent: float = 55.0,
    ) -> None:
        self._cpu_percent = cpu_percent
        self._cpu_count = cpu_count
        self._memory_total_mb = memory_total_mb
        self._memory_percent = memory_percent
        self._processes: tuple[ProcessEntry, ...] = (
            ProcessEntry(
                pid=1001,
                name="cortex_daemon.exe",
                username="SYSTEM",
                cpu_percent=1.2,
                memory_bytes=45000000,
                status="running",
                create_time_epoch=1700000000.0,
                ppid=4,
            ),
            ProcessEntry(
                pid=1002,
                name="explorer.exe",
                username="USER",
                cpu_percent=0.5,
                memory_bytes=120000000,
                status="running",
                create_time_epoch=1700000010.0,
                ppid=1001,
            ),
        )

    def set_cpu_percent(self, val: float) -> None:
        self._cpu_percent = val

    def set_memory_percent(self, val: float) -> None:
        self._memory_percent = val

    def get_cpu(self) -> tuple[CpuSnapshot, str | None]:
        return CpuSnapshot(
            percent=self._cpu_percent,
            core_count=self._cpu_count,
            per_core_percent=None,
        ), None

    def get_memory(self) -> tuple[MemorySnapshot, str | None]:
        avail = int(self._memory_total_mb * 1024 * 1024 * (1.0 - (self._memory_percent / 100.0)))
        return MemorySnapshot(
            total_bytes=int(self._memory_total_mb * 1024 * 1024),
            available_bytes=avail,
            used_bytes=int(self._memory_total_mb * 1024 * 1024) - avail,
            percent=self._memory_percent,
            commit_total_bytes=int(self._memory_total_mb * 1024 * 1024 * 1.5),
            commit_limit_bytes=int(self._memory_total_mb * 1024 * 1024 * 2.0),
            pressure_percent=75.0,
        ), None

    def get_processes(self, include_command_line: bool = False) -> tuple[ProcessSnapshot, str | None]:
        return ProcessSnapshot(processes=self._processes, total_process_count=2, was_truncated=False), None

    def get_network(self) -> tuple[NetworkSnapshot, str | None]:
        return NetworkSnapshot(
            nic_counters=(NicCounters("eth0", 1024000, 4096000, 100, 400),),
            connections=(),
            connection_count=0,
        ), None

    def get_uptime(self) -> float:
        return 86400.0

    def get_time(self) -> datetime:
        return datetime.fromtimestamp(1700000000.0, tz=UTC)

    def get_disk(self) -> tuple[DiskSnapshot, str | None]:
        return DiskSnapshot(volumes=()), None