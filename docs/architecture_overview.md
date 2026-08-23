# Cortex v1.0 Architecture Overview

## Philosophy

Cortex is built on these core principles:

- **Local-first**: All data processing occurs on the local machine. No cloud dependency for core functionality.
- **Event-driven**: System state changes are expressed as immutable events flowing through publishers and subscribers.
- **Read-only by default**: Cortex never modifies the operating system. It observes and analyzes system state.
- **Capability-sandboxed**: Every module and plugin receives explicit capabilities; unauthorized operations are rejected at the architectural boundary.
- **Modular & Lightweight**: Functionality is decomposed into cohesive, testable, independent modules with minimal dependencies.
- **Plugin-based**: Extensibility through explicit manifests with capability enforcement.
- **AI-ready**: Future reasoning modules integrate seamlessly via event protocols.
- **Explainable**: Diagnostic insights and episodes are human-understandable.

---

## Foundation Implementation Status

| Component | Status | Notes |
|:---|:---|:---|
| **CLI Presentation Layer** | `IMPLEMENTED` | Click-based CLI with `version`, `doctor`, `plugins`, `config`, and `status`. |
| **Application Bootstrap** | `IMPLEMENTED` | `create_app()` and `CortexApplication` managing service lifecycles. |
| **Configuration Subsystem** | `IMPLEMENTED` | `AppConfiguration` with default fallback, TOML loading, and environment variable overrides. |
| **Logging Subsystem** | `IMPLEMENTED` | ANSI terminal formatting and file logging with dynamic reconfiguration. |
| **Dependency Injection** | `IMPLEMENTED` | Explicit `DependencyContainer` supporting instances, factories, singletons, and cycle detection. |
| **Capability Sandbox** | `IMPLEMENTED` | Application-level capability boundary with `CapabilitySandbox` and `PermissionPolicy`. |
| **System Adapter Layer** | `IMPLEMENTED` | Segregated reader protocols (`CpuReader`, `MemoryReader`, `ProcessReader`, `NetworkReader`, `DiskReader`), `CapabilityAwareAdapter`, `PsutilSystemAdapter`, and `MockSystemAdapter`. |
| **Core Contracts & Models** | `IMPLEMENTED` | Immutable `Event`, `DetectedEvent`, `Episode`, `ObservationResult`, `HealthStatus`, and protocols. |
| **Plugin Architecture** | `IMPLEMENTED` | `PluginManifest` declaration, file discovery, capability verification, and lifecycle management. |
| **Automated Test Suite** | `IMPLEMENTED` | 35 comprehensive unit tests across all foundation modules. |
| **CPU/Memory/Disk Observers** | `PLANNED` | Part 1 / Part 2 milestones. |
| **Event Storage (JSONL / SQLite)** | `PLANNED` | Future persistence milestone. |
| **Timeline Engine & Episode Detection** | `PLANNED` | Future event-bus milestone. |
| **AI / Machine Learning Reasoning** | `FUTURE` | Long-term intelligence milestone. |
| **Action Execution Engine** | `FUTURE` | User-authorized action execution milestone. |

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Cortex CLI Layer                         │
│  (cortex_v1/cli.py: version, doctor, plugins, config, status)   │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Application Bootstrap                        │
│  (cortex_v1/core/bootstrap.py: create_app, CortexApplication)   │
└──────┬──────────────┬──────────────┬──────────────┬─────────────┘
       │              │              │              │
       ▼              ▼              ▼              ▼
┌──────────────┐┌──────────────┐┌──────────────┐┌─────────────────┐
│Configuration ││   Logging    ││  Dependency  ││  Plugin Loader  │
│(AppConfig)   ││   (Logger)   ││  Container   ││ (PluginLoader)  │
└──────────────┘└──────────────┘└──────┬───────┘└────────┬────────┘
                                       │                 │
                                       ▼                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Core Contracts & Protocols                     │
│  (Event, DetectedEvent, Episode, ObservationResult, ModuleSpec) │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Capability Sandbox Boundary                    │
│  (CapabilitySandbox: granular permission checking & enforcement)│
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                    System Adapter Layer                         │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │ CapabilityAwareAdapter (validates caller capability)      │  │
│  └─────────────────────────────┬─────────────────────────────┘  │
│                                │                                │
│       ┌────────────────────────┴────────────────────────┐       │
│       ▼                                                 ▼       │
│ ┌───────────────────────────┐             ┌───────────────────┐ │
│ │ PsutilSystemAdapter       │             │ MockSystemAdapter │ │
│ └───────────────────────────┘             └───────────────────┘ │
└────────────────────────────────┬────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                     Host Operating System                       │
└─────────────────────────────────────────────────────────────────┘
```

---

## Core Subsystems

### 1. Capability Sandbox
Cortex enforces an application-level capability boundary. When callers access system adapters, `CapabilityAwareAdapter` asserts that the caller's sandbox contains the required capability:
- `SYSTEM_CPU_READ` (`system.cpu.read`)
- `SYSTEM_MEMORY_READ` (`system.memory.read`)
- `SYSTEM_PROCESS_READ` (`system.process.read`)
- `SYSTEM_NETWORK_READ` (`system.network.read`)
- `SYSTEM_DISK_READ` (`system.disk.read`)
- `SYSTEM_INFO_READ` (`system.info.read`)
- `EVENTS_READ` (`events.read`)
- `EVENTS_EMIT` (`events.emit`)
- `TIMELINE_READ` (`timeline.read`)

*Note on in-process execution*: This boundary guarantees that Cortex's internal infrastructure and DI container do not grant unauthorized access. It is not an OS-level kernel sandbox.

### 2. Interface Segregation in Adapters
System metrics are separated into fine-grained protocols:
- `CpuReader`: `get_cpu() -> CpuSnapshot`
- `MemoryReader`: `get_memory() -> MemorySnapshot`
- `ProcessReader`: `get_processes(...) -> List[ProcessInfo]`, `find_process(pid) -> Optional[ProcessInfo]`
- `NetworkReader`: `get_network() -> NetworkSnapshot`
- `SystemInfoReader`: `get_uptime() -> float`, `get_time() -> datetime`

### 3. Explicit Dependency Container
The DI container avoids brittle reflection/introspection by using explicit registrations:
- `register_instance(key, instance)`
- `register_factory(key, factory, singleton=True/False)`
- `register_type(key, class, singleton=True/False)`
- `resolve(key)` with cycle detection (`CircularDependencyError`)

### 4. Plugin Architecture
Plugins declare an explicit `PluginManifest` or provide an adjacent `.json` manifest. `PluginLoader` verifies that all requested capabilities are permitted by the host sandbox before initializing the plugin.

---

## Test Suite Structure

```
cortex-v1/
└── tests/
    ├── __init__.py
    ├── test_configuration.py     # Configuration loading, validation, overrides
    ├── test_logging.py           # Logging system and custom formatter
    ├── test_di.py                # DI container registrations, lifecycles, cycle detection
    ├── test_contracts.py         # Models (Event, Episode, ObservationResult) & immutability
    ├── test_sandbox.py           # Capability sandbox and permission policies
    ├── test_adapters.py          # Reader protocols, Mock adapter, and capability enforcement
    ├── test_plugins.py           # Plugin manifests, discovery, and unauthorized rejection
    └── test_bootstrap.py         # Application lifecycle and CLI commands
```