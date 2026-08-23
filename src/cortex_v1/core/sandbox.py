"""Capability Sandboxing for Cortex v1.

Architectural Boundary:
-----------------------
This module implements an application-level capability boundary.
It prevents modules from accessing unauthorized subsystem interfaces through
Cortex's official adapter and service layers.

Note on Python Process Security:
--------------------------------
This is NOT an operating-system level security sandbox. Python code executing
within the same interpreter process has the technical capability to import arbitrary
modules (e.g. `import subprocess`). This limitation is inherent to in-process
execution. Cortex's capability system strictly ensures that Cortex's internal
architecture, dependency injection, and adapter layers do not provide
unrestricted or unauthorized access to system resources.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import Enum
from typing import Union


class Capability(str, Enum):
    """Enumeration of granular capabilities in Cortex."""

    # System Observation Capabilities
    SYSTEM_CPU_READ = "system.cpu.read"
    SYSTEM_MEMORY_READ = "system.memory.read"
    SYSTEM_PROCESS_READ = "system.process.read"
    SYSTEM_NETWORK_READ = "system.network.read"
    SYSTEM_DISK_READ = "system.disk.read"
    SYSTEM_INFO_READ = "system.info.read"

    # Event & Timeline Capabilities
    EVENTS_READ = "events.read"
    EVENTS_EMIT = "events.emit"
    TIMELINE_READ = "timeline.read"

    # Diagnostics Capabilities
    DIAGNOSTICS_RUN = "diagnostics.run"

    @classmethod
    def from_str(cls, value: str | Capability) -> Capability:
        """Coerce a string or Capability to a Capability enum instance."""
        if isinstance(value, cls):
            return value
        for item in cls:
            if item.value == value:
                return item
        raise ValueError(f"Unknown capability: {value}")


CapabilityType = Union[Capability, str]


class CapabilitySandbox:
    """Application-level capability boundary for a module context."""

    def __init__(
        self,
        module_name: str = "core",
        granted: Iterable[CapabilityType] | None = None,
    ) -> None:
        self._module_name = module_name
        self._granted: set[Capability] = set()
        if granted:
            for cap in granted:
                self._granted.add(Capability.from_str(cap))

    @property
    def module_name(self) -> str:
        return self._module_name

    def has_capability(self, capability: CapabilityType) -> bool:
        """Check if a specific capability is granted."""
        try:
            cap = Capability.from_str(capability)
            return cap in self._granted
        except ValueError:
            return False

    def assert_capability(self, capability: CapabilityType, operation: str = "") -> None:
        """Assert capability, raising PermissionError if unauthorized."""
        cap = Capability.from_str(capability)
        if cap not in self._granted:
            op_str = f" for operation '{operation}'" if operation else ""
            raise PermissionError(
                f"Module '{self._module_name}' lacks required capability: '{cap.value}'{op_str}. "
                "Cortex capability check failed."
            )

    def enumerate_capabilities(self) -> frozenset[Capability]:
        """Return all granted capabilities."""
        return frozenset(self._granted)

    def grant(self, *capabilities: CapabilityType) -> None:
        """Grant additional capabilities to this sandbox."""
        for cap in capabilities:
            self._granted.add(Capability.from_str(cap))

    def revoke(self, *capabilities: CapabilityType) -> None:
        """Revoke capabilities from this sandbox."""
        for cap in capabilities:
            cap_enum = Capability.from_str(cap)
            self._granted.discard(cap_enum)


class PermissionPolicy:
    """Pre-defined standard capability profiles."""

    CORE_CAPABILITIES: frozenset[Capability] = frozenset({
        Capability.SYSTEM_CPU_READ,
        Capability.SYSTEM_MEMORY_READ,
        Capability.SYSTEM_PROCESS_READ,
        Capability.SYSTEM_NETWORK_READ,
        Capability.SYSTEM_DISK_READ,
        Capability.SYSTEM_INFO_READ,
        Capability.EVENTS_READ,
        Capability.EVENTS_EMIT,
        Capability.TIMELINE_READ,
        Capability.DIAGNOSTICS_RUN,
    })

    CPU_OBSERVER: frozenset[Capability] = frozenset({
        Capability.SYSTEM_CPU_READ,
        Capability.SYSTEM_INFO_READ,
        Capability.EVENTS_EMIT,
    })

    MEMORY_OBSERVER: frozenset[Capability] = frozenset({
        Capability.SYSTEM_MEMORY_READ,
        Capability.SYSTEM_INFO_READ,
        Capability.EVENTS_EMIT,
    })

    PROCESS_OBSERVER: frozenset[Capability] = frozenset({
        Capability.SYSTEM_PROCESS_READ,
        Capability.SYSTEM_INFO_READ,
        Capability.EVENTS_EMIT,
    })

    NETWORK_OBSERVER: frozenset[Capability] = frozenset({
        Capability.SYSTEM_NETWORK_READ,
        Capability.SYSTEM_INFO_READ,
        Capability.EVENTS_EMIT,
    })

    DISK_OBSERVER: frozenset[Capability] = frozenset({
        Capability.SYSTEM_DISK_READ,
        Capability.SYSTEM_INFO_READ,
        Capability.EVENTS_EMIT,
    })

    @classmethod
    def for_profile(cls, profile: str) -> frozenset[Capability]:
        mapping = {
            "core": cls.CORE_CAPABILITIES,
            "cpu_observer": cls.CPU_OBSERVER,
            "memory_observer": cls.MEMORY_OBSERVER,
            "process_observer": cls.PROCESS_OBSERVER,
            "network_observer": cls.NETWORK_OBSERVER,
            "disk_observer": cls.DISK_OBSERVER,
        }
        return mapping.get(profile, frozenset())