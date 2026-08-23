"""Cortex Phase 1 — Immutable Snapshot Contracts.

Each snapshot is a frozen, slotted dataclass representing a single point-in-time
observation of one system domain. Fields follow these conventions:

- **type**: `Optional[T]` means the value *can* be unmeasurable. `T` alone means
  it is always available. No field has a default — construction must be explicit.
- **unit**: stated in the field docstring (percent_0_100, bytes, count, etc.).
- **valid range**: stated in the field docstring.
- **aggregation window**: `instantaneous` (single sample) or `cumulative` (since
  boot / last counter reset).
- **kind**: `instantaneous`, `cumulative`, or `derived` (with formula).

If a value cannot be measured, the caller passes `None` at the call site and
records the reason in the enclosing `ObservationResult.quality` — not here.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# CPU
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CpuSnapshot:
    """Immutable CPU observation snapshot.

    Represents a single measurement of CPU utilisation and core topology.
    """

    percent: float | None
    """Total CPU utilisation.
    Unit: percent_0_100 (0.0–100.0). Kind: instantaneous.
    Range: [0.0, 100.0]. None if the first sample has no prior baseline.
    """

    core_count: int | None
    """Number of logical CPU cores.
    Unit: count. Kind: instantaneous.
    Range: [1, ∞). None if the OS refused the query.
    """

    per_core_percent: tuple[float, ...] | None
    """Per-logical-core utilisation percentages.
    Unit: percent_0_100. Kind: instantaneous.
    Range: each element [0.0, 100.0]. None when per-core collection is
    disabled or unavailable. Length equals `core_count` when present.
    """


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MemorySnapshot:
    """Immutable memory observation snapshot.

    All byte fields use raw bytes (not MB) for lossless precision.
    `used_bytes` is derived: see its docstring for the exact formula.
    """

    total_bytes: int | None
    """Total physical memory installed.
    Unit: bytes. Kind: instantaneous.
    Range: [0, ∞). None if unmeasurable.
    """

    available_bytes: int | None
    """Memory available for new allocations without swapping.
    Unit: bytes. Kind: instantaneous.
    Range: [0, total_bytes]. None if unmeasurable.
    This is NOT the same as 'free' — it includes standby/cache pages
    that the OS can reclaim immediately.
    """

    used_bytes: int | None
    """Memory currently in use.
    Unit: bytes. Kind: derived.
    Formula: total_bytes - available_bytes.
    This differs from Windows Task Manager which may subtract cache
    differently. None if either total_bytes or available_bytes is None.
    """

    percent: float | None
    """Memory utilisation percentage.
    Unit: percent_0_100. Kind: derived.
    Formula: (used_bytes / total_bytes) * 100 when both are available.
    Range: [0.0, 100.0]. None if total_bytes or used_bytes is None.
    """

    commit_total_bytes: int | None
    """Total committed virtual memory (commit charge).
    Unit: bytes. Kind: instantaneous.
    Range: [0, ∞). None if unmeasurable.
    """

    commit_limit_bytes: int | None
    """Maximum committable virtual memory (commit limit).
    Unit: bytes. Kind: instantaneous.
    Range: [0, ∞). None if unmeasurable.
    """

    pressure_percent: float | None
    """Memory pressure proxy: commit_total / commit_limit * 100.
    Unit: percent_0_100. Kind: derived.
    Formula: (commit_total_bytes / commit_limit_bytes) * 100.
    Range: [0.0, 100+]. Values above 100 indicate overcommit.
    None if commit_total or commit_limit is None.
    Note: this does NOT treat standby/cache memory as pressure.
    High available_bytes with high cache is normal, not pressure.
    """


# ---------------------------------------------------------------------------
# Process
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProcessEntry:
    """Immutable record for a single observed process.

    Identity is (pid, create_time_epoch), never PID alone — PIDs are reused
    by the OS. A test must simulate PID reuse and assert two processes with
    the same PID but different create_time are not conflated.
    """

    pid: int
    """OS process identifier.
    Unit: count. Kind: instantaneous. Range: [0, ∞).
    """

    create_time_epoch: float | None
    """Process creation time as seconds since Unix epoch.
    Unit: seconds_since_epoch. Kind: instantaneous.
    Range: [0.0, ∞). None if access was denied.
    Combined with `pid` forms the true process identity.
    """

    name: str | None
    """Process image name (e.g. 'python.exe').
    Kind: instantaneous. None if access was denied.
    """

    ppid: int | None
    """Observed parent process ID. Stored for reference only —
    no process tree is constructed in Phase 1.
    Unit: count. Kind: instantaneous. Range: [0, ∞).
    None if the OS refused the query.
    """

    cpu_percent: float | None
    """Per-process CPU utilisation since last sample.
    Unit: percent_0_100. Kind: instantaneous.
    Range: [0.0, N*100.0] where N = logical core count.
    None if access was denied or first sample has no baseline.
    """

    memory_bytes: int | None
    """Process resident set size (RSS / working set).
    Unit: bytes. Kind: instantaneous.
    Range: [0, ∞). None if access was denied.
    """

    status: str | None
    """OS-reported process status string (e.g. 'running', 'sleeping', 'zombie').
    Kind: instantaneous. None if access was denied.
    """

    username: str | None
    """User account owning the process.
    Kind: instantaneous. None if access was denied (common for system processes).
    """


@dataclass(frozen=True, slots=True)
class ProcessSnapshot:
    """Immutable snapshot of the process table at one point in time.

    May be PARTIAL if some processes were inaccessible or the process cap
    was reached. Reasons are recorded in the enclosing ObservationResult.quality.
    """

    processes: tuple[ProcessEntry, ...]
    """Observed process entries.
    Each entry is a ProcessEntry. The tuple may be shorter than the actual
    process count if the per-cycle cap was reached or processes were skipped
    due to access errors.
    """

    total_process_count: int | None
    """Total number of processes the OS reports, before any cap or filtering.
    Unit: count. Kind: instantaneous. Range: [0, ∞).
    None if the count itself was unmeasurable.
    """

    was_truncated: bool
    """True if the process cap was reached and not all processes were inspected.
    Kind: instantaneous.
    """


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NicCounters:
    """Cumulative per-NIC I/O counters since boot (or last counter reset).

    These are raw cumulative values. Rate derivation requires two samples
    and an explicit time window — never presented as rates without stating
    the window.
    """

    nic_name: str
    """Network interface name (e.g. 'Ethernet', 'Wi-Fi').
    Kind: instantaneous.
    """

    bytes_sent: int | None
    """Cumulative bytes sent on this NIC since boot.
    Unit: bytes. Kind: cumulative. Range: [0, ∞).
    May wrap on 32-bit counters. None if unmeasurable.
    """

    bytes_received: int | None
    """Cumulative bytes received on this NIC since boot.
    Unit: bytes. Kind: cumulative. Range: [0, ∞).
    May wrap on 32-bit counters. None if unmeasurable.
    """

    packets_sent: int | None
    """Cumulative packets sent. Unit: count. Kind: cumulative.
    Range: [0, ∞). None if unmeasurable.
    """

    packets_received: int | None
    """Cumulative packets received. Unit: count. Kind: cumulative.
    Range: [0, ∞). None if unmeasurable.
    """


@dataclass(frozen=True, slots=True)
class ConnectionInfo:
    """Observed network connection metadata.

    Never captures payloads, hostnames from traffic, or packet contents.
    """

    family: str | None
    """Address family (e.g. 'AF_INET', 'AF_INET6'). Kind: instantaneous.
    None if unmeasurable.
    """

    conn_type: str | None
    """Connection type (e.g. 'SOCK_STREAM', 'SOCK_DGRAM'). Kind: instantaneous.
    None if unmeasurable.
    """

    local_addr: str | None
    """Local address as 'ip:port' string. Kind: instantaneous.
    None if unmeasurable.
    """

    remote_addr: str | None
    """Remote address as 'ip:port' string. Kind: instantaneous.
    None if no remote endpoint or unmeasurable.
    """

    status: str | None
    """TCP connection status (e.g. 'ESTABLISHED', 'LISTEN'). Kind: instantaneous.
    None for non-TCP or unmeasurable.
    """

    pid: int | None
    """Owning process ID — only when attribution is reliable.
    Kind: instantaneous. None when elevation is needed but not held,
    or when the OS cannot attribute the connection.
    Never a guess.
    """


@dataclass(frozen=True, slots=True)
class NetworkSnapshot:
    """Immutable network observation snapshot.

    Combines per-NIC cumulative counters and connection metadata.
    """

    nic_counters: tuple[NicCounters, ...]
    """Per-NIC I/O counters. May be empty if no NICs were measurable."""

    connections: tuple[ConnectionInfo, ...]
    """Observed network connections. May be incomplete if elevation was
    required but not held — the reason is in ObservationResult.quality.
    """

    connection_count: int | None
    """Total number of connections the OS reports, before any filtering.
    Unit: count. Kind: instantaneous. None if unmeasurable.
    """


# ---------------------------------------------------------------------------
# Disk
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DiskVolumeCounters:
    """Cumulative I/O counters for a single disk or volume.

    All byte and operation counts are cumulative since boot (or last
    counter reset). Rate derivation requires two samples and an explicit
    time window.
    """

    device: str
    """Device or volume name (e.g. 'C:', 'PhysicalDrive0').
    Kind: instantaneous.
    """

    read_bytes: int | None
    """Cumulative bytes read since boot.
    Unit: bytes. Kind: cumulative. Range: [0, ∞).
    None if unmeasurable.
    """

    write_bytes: int | None
    """Cumulative bytes written since boot.
    Unit: bytes. Kind: cumulative. Range: [0, ∞).
    None if unmeasurable.
    """

    read_count: int | None
    """Cumulative read operations since boot.
    Unit: count. Kind: cumulative. Range: [0, ∞).
    None if unmeasurable.
    """

    write_count: int | None
    """Cumulative write operations since boot.
    Unit: count. Kind: cumulative. Range: [0, ∞).
    None if unmeasurable.
    """


@dataclass(frozen=True, slots=True)
class DiskSnapshot:
    """Immutable disk observation snapshot.

    Contains per-volume cumulative I/O counters. No file contents,
    no path enumeration — counters only.
    """

    volumes: tuple[DiskVolumeCounters, ...]
    """Per-volume I/O counters. May be empty if no volumes were measurable."""
