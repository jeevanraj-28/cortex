"""Cortex v1.0 - Local-first, event-driven intelligence layer.

Philosophy: Local-first, Event-driven, Read-only by default, Capability-sandboxed,
Modular, Plugin-based, AI-ready, Explainable.
Cortex never modifies the operating system. It only observes.
"""

from cortex_v1.core.adapters import (
    CapabilityAwareAdapter,
    CpuReader,
    CpuSnapshot,
    DiskReader,
    DiskSnapshot,
    MemoryReader,
    MemorySnapshot,
    MockSystemAdapter,
    NetworkReader,
    NetworkSnapshot,
    ProcessReader,
    ProcessSnapshot,
    PsutilSystemAdapter,
    SystemAdapter,
    SystemInfoReader,
)
from cortex_v1.core.bootstrap import CortexApplication, create_app
from cortex_v1.core.capability_probe import CapabilityProbe, CapabilityProbeResult
from cortex_v1.core.clock import (
    Clock,
    DeterministicRandom,
    ManualClock,
    RandomGenerator,
    SystemClock,
    SystemRandom,
)
from cortex_v1.core.configuration import AppConfiguration, get_config
from cortex_v1.core.contracts import (
    CapabilityStatus,
    CortexModule,
    DetectedEvent,
    Episode,
    Event,
    EventObserver,
    EventProcessor,
    HealthStatus,
    ModuleSpec,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.di import DependencyContainer, get_container, inject
from cortex_v1.core.logging import CortexFormatter, cortex_logger, setup_logging
from cortex_v1.core.observers import (
    BaseObserver,
    CpuObserver,
    DiskObserver,
    MemoryObserver,
    NetworkObserver,
    ProcessObserver,
)
from cortex_v1.core.plugins import PluginInterface, PluginLoader, PluginManifest
from cortex_v1.core.sandbox import Capability, CapabilitySandbox, PermissionPolicy
from cortex_v1.core.scheduler import ObservationScheduler, ObserverHealth

__version__ = "1.0.0"

__all__ = [
    "AppConfiguration",
    "BaseObserver",
    "Capability",
    "CapabilityAwareAdapter",
    "CapabilityProbe",
    "CapabilityProbeResult",
    "CapabilitySandbox",
    "CapabilityStatus",
    "Clock",
    "CortexApplication",
    "CortexFormatter",
    "CortexModule",
    "CpuObserver",
    "CpuReader",
    "CpuSnapshot",
    "DependencyContainer",
    "DetectedEvent",
    "DeterministicRandom",
    "DiskObserver",
    "DiskReader",
    "DiskSnapshot",
    "Episode",
    "Event",
    "EventObserver",
    "EventProcessor",
    "HealthStatus",
    "ManualClock",
    "MemoryObserver",
    "MemoryReader",
    "MemorySnapshot",
    "MockSystemAdapter",
    "ModuleSpec",
    "NetworkObserver",
    "NetworkReader",
    "NetworkSnapshot",
    "ObservationQuality",
    "ObservationResult",
    "ObservationScheduler",
    "ObservationStatus",
    "ObserverHealth",
    "PermissionPolicy",
    "PluginInterface",
    "PluginLoader",
    "PluginManifest",
    "ProcessObserver",
    "ProcessReader",
    "ProcessSnapshot",
    "PsutilSystemAdapter",
    "RandomGenerator",
    "SystemAdapter",
    "SystemClock",
    "SystemInfoReader",
    "SystemRandom",
    "__version__",
    "cortex_logger",
    "create_app",
    "get_config",
    "get_container",
    "inject",
    "setup_logging",
]