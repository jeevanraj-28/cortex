"""Host Capability Probing for Cortex v1.

Evaluates platform realities and host capability availability.
Whereas `CapabilitySandbox` and `PermissionPolicy` enforce whether a module
is *permitted* to perform an action, `CapabilityProbe` evaluates whether it
is *possible* on this host machine (OS support, kernel counters, elevation).
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass

from cortex_v1.core.contracts import CapabilityStatus
from cortex_v1.core.sandbox import Capability

logger = logging.getLogger("cortex.capability_probe")


def default_elevation_check() -> bool:
    """Check if the current process is running with administrative/root privileges."""
    if sys.platform == "win32":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0  # type: ignore[attr-defined]
    except Exception:
        return False


@dataclass(frozen=True, slots=True)
class CapabilityProbeResult:
    """Outcome of probing a single host capability."""

    capability: Capability
    status: CapabilityStatus
    mechanism: str
    requires_elevation: bool = False
    has_elevation: bool = False
    reason: str | None = None

    @property
    def is_operable(self) -> bool:
        """True if the capability is SUPPORTED and ready for normal collection."""
        return self.status == CapabilityStatus.SUPPORTED

    @property
    def is_supported(self) -> bool:
        """True if the capability is SUPPORTED."""
        return self.status == CapabilityStatus.SUPPORTED

    @property
    def should_schedule(self) -> bool:
        """True if an observer for this capability should be scheduled.

        UNSUPPORTED observers are never scheduled (the OS will never support it).
        UNAVAILABLE observers are scheduled and will return UNAVAILABLE results
        while periodic re-probing checks for state changes.
        """
        return self.status != CapabilityStatus.UNSUPPORTED


class CapabilityProbe:
    """Probes and caches host system capabilities."""

    def __init__(
        self,
        elevation_checker: Callable[[], bool] | None = None,
        custom_probers: dict[Capability, Callable[[bool], CapabilityProbeResult]] | None = None,
    ) -> None:
        self._elevation_checker = elevation_checker or default_elevation_check
        self._custom_probers = custom_probers or {}
        self._cache: dict[Capability, CapabilityProbeResult] = {}

    @property
    def cached_results(self) -> dict[Capability, CapabilityProbeResult]:
        """Return a copy of all cached probe results."""
        return dict(self._cache)

    def get_result(self, capability: Capability) -> CapabilityProbeResult:
        """Retrieve probe result for a specific capability, probing if not cached."""
        if capability not in self._cache:
            self._cache[capability] = self._probe_single(capability)
        return self._cache[capability]

    def probe_all(self) -> dict[Capability, CapabilityProbeResult]:
        """Probe all members of the Capability enum and update the cache."""
        has_admin = self._elevation_checker()
        for cap in Capability:
            self._cache[cap] = self._probe_single(cap, has_admin=has_admin)
        return dict(self._cache)

    def _probe_single(
        self, capability: Capability, has_admin: bool | None = None
    ) -> CapabilityProbeResult:
        if has_admin is None:
            has_admin = self._elevation_checker()

        if capability in self._custom_probers:
            return self._custom_probers[capability](has_admin)

        # Default prober rules based on ADR-011 (psutil-first)
        if capability == Capability.SYSTEM_CPU_READ:
            return self._probe_cpu(has_admin)
        if capability == Capability.SYSTEM_MEMORY_READ:
            return self._probe_memory(has_admin)
        if capability == Capability.SYSTEM_PROCESS_READ:
            return self._probe_process(has_admin)
        if capability == Capability.SYSTEM_NETWORK_READ:
            return self._probe_network(has_admin)
        if capability == Capability.SYSTEM_DISK_READ:
            return self._probe_disk(has_admin)
        if capability == Capability.SYSTEM_INFO_READ:
            return CapabilityProbeResult(
                capability=capability,
                status=CapabilityStatus.SUPPORTED,
                mechanism="platform.uname + clock",
                requires_elevation=False,
                has_elevation=has_admin,
            )
        if capability in {
            Capability.EVENTS_READ,
            Capability.EVENTS_EMIT,
            Capability.TIMELINE_READ,
            Capability.DIAGNOSTICS_RUN,
        }:
            return CapabilityProbeResult(
                capability=capability,
                status=CapabilityStatus.SUPPORTED,
                mechanism="in-memory",
                requires_elevation=False,
                has_elevation=has_admin,
            )

        return CapabilityProbeResult(
            capability=capability,
            status=CapabilityStatus.UNSUPPORTED,
            mechanism="none",
            requires_elevation=False,
            has_elevation=has_admin,
            reason=f"No probe implementation for capability: {capability.value}",
        )

    def _probe_cpu(self, has_admin: bool) -> CapabilityProbeResult:
        try:
            import psutil
            psutil.cpu_percent(interval=None)
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_CPU_READ,
                status=CapabilityStatus.SUPPORTED,
                mechanism="psutil.cpu_percent",
                requires_elevation=False,
                has_elevation=has_admin,
            )
        except ImportError:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_CPU_READ,
                status=CapabilityStatus.FAILED,
                mechanism="psutil.cpu_percent",
                requires_elevation=False,
                has_elevation=has_admin,
                reason="psutil dependency is not installed",
            )
        except Exception as err:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_CPU_READ,
                status=CapabilityStatus.UNAVAILABLE,
                mechanism="psutil.cpu_percent",
                requires_elevation=False,
                has_elevation=has_admin,
                reason=f"CPU counters query failed: {err}",
            )

    def _probe_memory(self, has_admin: bool) -> CapabilityProbeResult:
        try:
            import psutil
            psutil.virtual_memory()
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_MEMORY_READ,
                status=CapabilityStatus.SUPPORTED,
                mechanism="psutil.virtual_memory",
                requires_elevation=False,
                has_elevation=has_admin,
            )
        except ImportError:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_MEMORY_READ,
                status=CapabilityStatus.FAILED,
                mechanism="psutil.virtual_memory",
                requires_elevation=False,
                has_elevation=has_admin,
                reason="psutil dependency is not installed",
            )
        except Exception as err:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_MEMORY_READ,
                status=CapabilityStatus.UNAVAILABLE,
                mechanism="psutil.virtual_memory",
                requires_elevation=False,
                has_elevation=has_admin,
                reason=f"Memory status query failed: {err}",
            )

    def _probe_process(self, has_admin: bool) -> CapabilityProbeResult:
        try:
            import psutil
            next(psutil.process_iter(["pid", "name"]), None)
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_PROCESS_READ,
                status=CapabilityStatus.SUPPORTED,
                mechanism="psutil.process_iter",
                requires_elevation=False,
                has_elevation=has_admin,
            )
        except ImportError:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_PROCESS_READ,
                status=CapabilityStatus.FAILED,
                mechanism="psutil.process_iter",
                requires_elevation=False,
                has_elevation=has_admin,
                reason="psutil dependency is not installed",
            )
        except Exception as err:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_PROCESS_READ,
                status=CapabilityStatus.UNAVAILABLE,
                mechanism="psutil.process_iter",
                requires_elevation=False,
                has_elevation=has_admin,
                reason=f"Process iteration failed: {err}",
            )

    def _probe_network(self, has_admin: bool) -> CapabilityProbeResult:
        try:
            import psutil
            psutil.net_io_counters(pernic=True)
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_NETWORK_READ,
                status=CapabilityStatus.SUPPORTED,
                mechanism="psutil.net_io_counters",
                requires_elevation=False,
                has_elevation=has_admin,
            )
        except ImportError:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_NETWORK_READ,
                status=CapabilityStatus.FAILED,
                mechanism="psutil.net_io_counters",
                requires_elevation=False,
                has_elevation=has_admin,
                reason="psutil dependency is not installed",
            )
        except Exception as err:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_NETWORK_READ,
                status=CapabilityStatus.UNAVAILABLE,
                mechanism="psutil.net_io_counters",
                requires_elevation=False,
                has_elevation=has_admin,
                reason=f"Network counters query failed: {err}",
            )

    def _probe_disk(self, has_admin: bool) -> CapabilityProbeResult:
        try:
            import psutil
            psutil.disk_io_counters(perdisk=True)
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_DISK_READ,
                status=CapabilityStatus.SUPPORTED,
                mechanism="psutil.disk_io_counters",
                requires_elevation=False,
                has_elevation=has_admin,
            )
        except ImportError:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_DISK_READ,
                status=CapabilityStatus.FAILED,
                mechanism="psutil.disk_io_counters",
                requires_elevation=False,
                has_elevation=has_admin,
                reason="psutil dependency is not installed",
            )
        except Exception as err:
            return CapabilityProbeResult(
                capability=Capability.SYSTEM_DISK_READ,
                status=CapabilityStatus.UNAVAILABLE,
                mechanism="psutil.disk_io_counters",
                requires_elevation=False,
                has_elevation=has_admin,
                reason=f"Disk I/O query failed: {err}",
            )

    def format_effective_config(self) -> str:
        """Format a human-readable effective configuration table of all capabilities."""
        lines = [
            "====================== Effective Capability Configuration ======================",
            f"{'Capability':<24} | {'Status':<12} | {'Mechanism':<24} | {'Elevation':<10} | {'Reason'}",
            "-" * 88,
        ]
        results = self.probe_all()
        for cap, res in sorted(results.items(), key=lambda x: x[0].value):
            elev = "held" if res.has_elevation else "standard"
            reason = res.reason or "-"
            lines.append(
                f"{cap.value:<24} | {res.status.value:<12} | {res.mechanism:<24} | {elev:<10} | {reason}"
            )
        lines.append("=" * 88)
        return "\n".join(lines)
