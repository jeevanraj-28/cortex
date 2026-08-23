# Cortex v1.0

Local-first, event-driven intelligence layer for your system.

Cortex observes system state and creates understanding from raw metrics.
It never modifies the operating system - it only observes.

## Philosophy

- **Local-first**: All data processing occurs on the local machine.
- **Event-driven**: System state changes are expressed as events.
- **Read-only**: Cortex never modifies the operating system.
- **Capability sandboxed**: Every module receives only the permissions it needs.
- **Modular**: Functionality is decomposed into independent modules.
- **Plugin based**: New functionality is added through plugins.
- **AI-ready**: The architecture is designed for AI/ML reasoning modules.
- **Explainable**: Every decision and observation must be explainable.

## Current Status: Part 1 - Foundation

This is the engineering foundation that every future subsystem will use.
Observers, storage, reasoning, and AI belong to future phases.

## Project Structure

```
cortex-v1/
├── src/
│   └── cortex_v1/
│       ├── cli.py              # CLI skeleton
│       └── core/
│           ├── configuration.py  # Configuration system
│           ├── logging.py        # Logging system
│           ├── di.py             # Dependency injection
│           ├── plugins.py        # Plugin loader
│           ├── sandbox.py        # Capability sandbox interfaces
│           ├── adapters.py       # System adapter interfaces
│           ├── contracts.py      # Core contracts
│           ├── abstractions.py   # Base abstractions
│           └── bootstrap.py      # Application bootstrap
├── tests/                      # Testing structure
├── docs/                       # Architecture documentation
├── pyproject.toml
└── README.md
```

## Installation

```bash
python -m pip install -e .
```

## Usage

```bash
cortex --version        # Show version
cortex doctor           # System health
cortex plugins          # Plugin management
cortex config           # Configuration
cortex system           # System status
```

## Reference

The v0.1 Observer Prototype in `08_Prototype/v0.1-observer/` is a frozen
proof of concept. It is preserved for reference and is not part of the
production architecture.
