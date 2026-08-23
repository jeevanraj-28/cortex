"""Plugin discovery, validation, and loading for Cortex v1.

Foundation Design:
------------------
Plugins in Cortex must declare explicit metadata (manifest) including requested capabilities.
Capability requests are verified against host permissions before the plugin is activated.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from cortex_v1.core.contracts import ModuleSpec
from cortex_v1.core.di import DependencyContainer, get_container
from cortex_v1.core.sandbox import Capability, CapabilitySandbox


class UnauthorizedPluginError(PermissionError):
    """Raised when a plugin requests capabilities not permitted by the host sandbox."""


class PluginValidationError(ValueError):
    """Raised when a plugin manifest or structure is invalid."""


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """Explicit metadata manifest for a Cortex plugin."""

    name: str
    version: str
    module_type: str = "observer"  # observer, reasoner, exporter, diagnostics, command
    capabilities: frozenset[Capability] = field(default_factory=frozenset)
    description: str = ""
    author: str = ""
    entry_point: str = "create_plugin"

    def to_module_spec(self) -> ModuleSpec:
        return ModuleSpec(
            name=self.name,
            version=self.version,
            module_type=self.module_type,
            capabilities=frozenset(c.value for c in self.capabilities),
            description=self.description,
            author=self.author,
        )


class PluginInterface(Protocol):
    """Protocol that all loaded plugins must satisfy."""

    @property
    def manifest(self) -> PluginManifest:
        ...

    def initialize(self, container: DependencyContainer) -> None:
        ...

    def shutdown(self) -> None:
        ...


class PluginLoader:
    """Discovers, validates, and manages plugins."""

    def __init__(
        self,
        plugin_dirs: list[Path] | None = None,
        host_sandbox: CapabilitySandbox | None = None,
        container: DependencyContainer | None = None,
    ) -> None:
        self._plugin_dirs = plugin_dirs or [Path("plugins")]
        self._host_sandbox = host_sandbox or CapabilitySandbox("host")
        self._container = container or get_container()
        self._discovered_manifests: dict[str, PluginManifest] = {}
        self._loaded_plugins: dict[str, Any] = {}
        self._logger = logging.getLogger("cortex.plugins")

    @property
    def discovered_manifests(self) -> dict[str, PluginManifest]:
        return dict(self._discovered_manifests)

    @property
    def loaded_plugins(self) -> dict[str, Any]:
        return dict(self._loaded_plugins)

    def discover(self) -> dict[str, PluginManifest]:
        """Discover all plugins in configured plugin directories."""
        self._discovered_manifests.clear()

        for directory in self._plugin_dirs:
            if not directory.exists() or not directory.is_dir():
                continue

            for py_file in directory.glob("*.py"):
                if py_file.name.startswith("_"):
                    continue

                try:
                    manifest = self._inspect_file_manifest(py_file)
                    if manifest:
                        self._discovered_manifests[manifest.name] = manifest
                except Exception as e:
                    self._logger.warning(f"Error inspecting plugin file '{py_file}': {e}")

        return self.discovered_manifests

    def _inspect_file_manifest(self, file_path: Path) -> PluginManifest | None:
        """Inspect a python file to extract its PluginManifest."""
        # Check for adjacent manifest.json
        json_manifest = file_path.with_suffix(".json")
        if json_manifest.exists():
            try:
                data = json.loads(json_manifest.read_text(encoding="utf-8"))
                caps = frozenset(Capability.from_str(c) for c in data.get("capabilities", []))
                return PluginManifest(
                    name=data.get("name", file_path.stem),
                    version=data.get("version", "1.0.0"),
                    module_type=data.get("module_type", "observer"),
                    capabilities=caps,
                    description=data.get("description", ""),
                    author=data.get("author", ""),
                    entry_point=data.get("entry_point", "create_plugin"),
                )
            except Exception as e:
                self._logger.warning(f"Failed to read json manifest {json_manifest}: {e}")

        # Safely import the module to read PLUGIN_MANIFEST or get_manifest
        module_name = f"cortex_plugin_{file_path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, file_path)
        if spec is None or spec.loader is None:
            return None

        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as e:
            self._logger.warning(f"Failed to execute plugin module '{file_path}': {e}")
            return None

        # Check for explicit MANIFEST or PLUGIN_MANIFEST
        manifest_obj = getattr(module, "PLUGIN_MANIFEST", None) or getattr(module, "MANIFEST", None)
        if isinstance(manifest_obj, PluginManifest):
            return manifest_obj
        if isinstance(manifest_obj, dict):
            caps = frozenset(Capability.from_str(c) for c in manifest_obj.get("capabilities", []))
            return PluginManifest(
                name=manifest_obj.get("name", file_path.stem),
                version=manifest_obj.get("version", "1.0.0"),
                module_type=manifest_obj.get("module_type", "observer"),
                capabilities=caps,
                description=manifest_obj.get("description", ""),
                author=manifest_obj.get("author", ""),
                entry_point=manifest_obj.get("entry_point", "create_plugin"),
            )

        if hasattr(module, "create_plugin"):
            return PluginManifest(
                name=file_path.stem,
                version="1.0.0",
                module_type="observer",
                capabilities=frozenset(),
                description=getattr(module, "__doc__", "") or "",
            )

        return None

    def validate_capabilities(self, manifest: PluginManifest) -> None:
        """Verify that all requested capabilities are permitted by host sandbox."""
        unauthorized: set[Capability] = set()
        for cap in manifest.capabilities:
            if not self._host_sandbox.has_capability(cap):
                unauthorized.add(cap)

        if unauthorized:
            missing_str = ", ".join(c.value for c in unauthorized)
            raise UnauthorizedPluginError(
                f"Plugin '{manifest.name}' requested unauthorized capabilities: [{missing_str}]."
            )

    def load(self, plugin_name: str) -> Any:
        """Load, validate, and initialize a plugin by name."""
        if plugin_name in self._loaded_plugins:
            return self._loaded_plugins[plugin_name]

        if not self._discovered_manifests:
            self.discover()

        manifest = self._discovered_manifests.get(plugin_name)
        if not manifest:
            raise PluginValidationError(f"Plugin '{plugin_name}' not found in discovered plugins.")

        # 1. Validate capability requirements
        self.validate_capabilities(manifest)

        # 2. Find file and load
        for directory in self._plugin_dirs:
            py_file = directory / f"{plugin_name}.py"
            if py_file.exists():
                module_name = f"cortex_plugin_{plugin_name}"
                spec = importlib.util.spec_from_file_location(module_name, py_file)
                if spec is None or spec.loader is None:
                    raise PluginValidationError(f"Cannot load module spec for '{py_file}'.")

                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)

                factory = getattr(module, manifest.entry_point, None)
                if not callable(factory):
                    raise PluginValidationError(
                        f"Plugin '{plugin_name}' has no callable entry point '{manifest.entry_point}'."
                    )

                plugin_instance = factory()

                if hasattr(plugin_instance, "initialize") and callable(plugin_instance.initialize):
                    plugin_instance.initialize(self._container)

                self._loaded_plugins[plugin_name] = plugin_instance
                return plugin_instance

        raise PluginValidationError(f"Plugin source file for '{plugin_name}' was not found.")

    def load_all(self) -> dict[str, Any]:
        """Load all discovered plugins that pass validation."""
        self.discover()
        for name, manifest in list(self._discovered_manifests.items()):
            try:
                self.load(name)
            except UnauthorizedPluginError as e:
                self._logger.warning(f"Skipping unauthorized plugin '{name}': {e}")
            except Exception as e:
                self._logger.error(f"Failed to load plugin '{name}': {e}")

        return self.loaded_plugins

    def unload(self, plugin_name: str) -> bool:
        """Unload and shutdown a loaded plugin."""
        if plugin_name in self._loaded_plugins:
            plugin = self._loaded_plugins.pop(plugin_name)
            if hasattr(plugin, "shutdown") and callable(plugin.shutdown):
                try:
                    plugin.shutdown()
                except Exception as e:
                    self._logger.warning(f"Error during plugin '{plugin_name}' shutdown: {e}")
            return True
        return False