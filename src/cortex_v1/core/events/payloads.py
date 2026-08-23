"""Typed event payloads — one frozen dataclass per EventType.

Each payload carries domain-specific data extracted by a promoter from
an ObservationResult snapshot. All fields are explicit (no defaults).
Numeric fields document units, ranges, and what None/unavailable means.
"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "ProcessStartedPayload",
    "ProcessExitedPayload",
    "NetworkConnectionOpenedPayload",
    "NetworkConnectionClosedPayload",
    "CpuThresholdCrossedPayload",
    "MemoryPressureChangedPayload",
    "DiskActivityChangedPayload",
]


@dataclass(frozen=True, slots=True)
class ProcessStartedPayload:
    """Payload for PROCESS_STARTED events.

    Identity is (pid, create_time_epoch), never PID alone.
    """

    image_name: str | None
    """Process image name (e.g. 'python.exe'). None if access denied."""

    pid: int
    """OS process identifier. Unit: count. Range: [0, ∞)."""

    create_time_epoch: float
    """Process creation time as seconds since Unix epoch.
    Unit: seconds_since_epoch. Range: [0.0, ∞).
    Combined with pid forms the true process identity.
    """

    command_line: str | None
    """Full command line. None if access denied or unavailable."""

    username: str | None
    """User account owning the process. None if access denied."""

    parent_pid: int | None
    """Parent PID at observation time. None if unavailable."""

    parent_create_time_epoch: float | None
    """Parent creation time. None if unavailable."""


@dataclass(frozen=True, slots=True)
class ProcessExitedPayload:
    """Payload for PROCESS_EXITED events.

    exit_code is None with exit_code_availability='NOT_OBSERVABLE' for
    non-child processes — never 0.
    """

    image_name: str | None
    """Process image name. None if it was unknown at exit."""

    pid: int
    """OS process identifier. Unit: count."""

    create_time_epoch: float
    """Process creation time. Unit: seconds_since_epoch."""

    exit_code: int | None
    """Process exit code. None when not observable (non-child processes).
    Never fabricated as 0.
    """

    exit_code_availability: str
    """'OBSERVED' | 'NOT_OBSERVABLE'. Describes why exit_code may be None."""

    observed_lifetime_seconds: float
    """Lower bound on process lifetime in seconds.
    Unit: seconds. Range: [0.0, ∞).
    This is a lower bound because we only know when we first/last saw it.
    """


@dataclass(frozen=True, slots=True)
class NetworkConnectionOpenedPayload:
    """Payload for NETWORK_CONNECTION_OPENED events."""

    family: str | None
    """Address family (e.g. 'AF_INET'). None if unmeasurable."""

    kind: str | None
    """Socket type (e.g. 'SOCK_STREAM'). None if unmeasurable."""

    local_endpoint: str | None
    """Local address as 'ip:port'. None if unmeasurable."""

    remote_endpoint: str | None
    """Remote address as 'ip:port'. None if no remote or unmeasurable."""

    pid: int | None
    """Owning process ID. None when attribution unavailable."""

    create_time_epoch: float | None
    """Owning process creation time. None when attribution unavailable."""

    image_name: str | None
    """Owning process image name. None when unavailable."""

    attribution_available: bool
    """True if pid/create_time are reliably attributed."""


@dataclass(frozen=True, slots=True)
class NetworkConnectionClosedPayload:
    """Payload for NETWORK_CONNECTION_CLOSED events."""

    family: str | None
    """Address family. None if unmeasurable."""

    kind: str | None
    """Socket type. None if unmeasurable."""

    local_endpoint: str | None
    """Local address as 'ip:port'. None if unmeasurable."""

    remote_endpoint: str | None
    """Remote address as 'ip:port'. None if unmeasurable."""

    pid: int | None
    """Owning process ID. None when attribution unavailable."""

    create_time_epoch: float | None
    """Owning process creation time. None when attribution unavailable."""

    image_name: str | None
    """Owning process image name. None when unavailable."""

    attribution_available: bool
    """True if pid/create_time are reliably attributed."""


@dataclass(frozen=True, slots=True)
class CpuThresholdCrossedPayload:
    """Payload for CPU_THRESHOLD_CROSSED events.

    Emitted when CPU utilisation crosses a configured threshold
    with hysteresis (enter/exit differ to avoid flapping).
    """

    direction: str
    """'ENTERED' or 'EXITED'. The transition direction."""

    threshold_percent: float
    """The threshold that was crossed.
    Unit: percent_0_100. Range: [0.0, 100.0].
    """

    actual_percent: float
    """The measured CPU percentage at crossing.
    Unit: percent_0_100. Range: [0.0, 100.0].
    """

    consecutive_samples: int
    """Number of consecutive samples confirming this state.
    Unit: count. Range: [1, ∞).
    """


@dataclass(frozen=True, slots=True)
class MemoryPressureChangedPayload:
    """Payload for MEMORY_PRESSURE_CHANGED events.

    Pressure is derived from available_bytes as % of total_bytes.
    Cache is NOT pressure — this is stated in the docstring and
    enforced by the promoter.
    """

    previous_level: str
    """Previous pressure level: 'NORMAL'|'ELEVATED'|'HIGH'|'CRITICAL'."""

    new_level: str
    """New pressure level: 'NORMAL'|'ELEVATED'|'HIGH'|'CRITICAL'."""

    available_bytes: int
    """Memory available for new allocations.
    Unit: bytes. Range: [0, ∞).
    """

    total_bytes: int
    """Total physical memory installed.
    Unit: bytes. Range: [0, ∞).
    """

    available_percent: float
    """available_bytes / total_bytes * 100.
    Unit: percent_0_100. Range: [0.0, 100.0].
    """


@dataclass(frozen=True, slots=True)
class DiskActivityChangedPayload:
    """Payload for DISK_ACTIVITY_CHANGED events.

    Rates are per-second over the actual elapsed monotonic interval,
    not the configured interval.
    """

    device: str
    """Device or volume name (e.g. 'C:')."""

    previous_level: str
    """Previous activity level: 'IDLE'|'LOW'|'MODERATE'|'HIGH'."""

    new_level: str
    """New activity level: 'IDLE'|'LOW'|'MODERATE'|'HIGH'."""

    read_bytes_per_second: float | None
    """Read rate over elapsed interval.
    Unit: bytes/second. Range: [0.0, ∞). None if counter reset detected.
    """

    write_bytes_per_second: float | None
    """Write rate over elapsed interval.
    Unit: bytes/second. Range: [0.0, ∞). None if counter reset detected.
    """

    elapsed_seconds: float
    """Actual elapsed monotonic seconds between samples.
    Unit: seconds. Range: (0.0, ∞).
    """
