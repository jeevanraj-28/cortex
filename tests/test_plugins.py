from pathlib import Path

import pytest

from cortex_v1.core.plugins import (
    PluginLoader,
    PluginManifest,
    UnauthorizedPluginError,
)
from cortex_v1.core.sandbox import Capability, CapabilitySandbox


def test_plugin_manifest_conversion():
    manifest = PluginManifest(
        name="test_obs",
        version="1.2.0",
        module_type="observer",
        capabilities=frozenset([Capability.SYSTEM_CPU_READ]),
        description="CPU plugin",
    )
    spec = manifest.to_module_spec()
    assert spec.name == "test_obs"
    assert "system.cpu.read" in spec.capabilities


def test_plugin_discovery_and_loading(tmp_path: Path):
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()

    # Create a valid plugin file
    plugin_file = plugins_dir / "custom_observer.py"
    plugin_code = """
from cortex_v1.core.plugins import PluginManifest
from cortex_v1.core.sandbox import Capability

PLUGIN_MANIFEST = PluginManifest(
    name="custom_observer",
    version="1.0.0",
    module_type="observer",
    capabilities=frozenset([Capability.SYSTEM_CPU_READ]),
    description="Custom CPU observer",
)

class CustomObserverPlugin:
    def __init__(self):
        self.initialized = False

    def initialize(self, container):
        self.initialized = True

    def shutdown(self):
        self.initialized = False

def create_plugin():
    return CustomObserverPlugin()
"""
    plugin_file.write_text(plugin_code, encoding="utf-8")

    # Host grants CPU read
    host_sandbox = CapabilitySandbox("host", granted=[Capability.SYSTEM_CPU_READ])
    loader = PluginLoader(plugin_dirs=[plugins_dir], host_sandbox=host_sandbox)

    manifests = loader.discover()
    assert "custom_observer" in manifests
    assert manifests["custom_observer"].version == "1.0.0"

    plugin_instance = loader.load("custom_observer")
    assert plugin_instance is not None
    assert plugin_instance.initialized is True

    # Unload
    assert loader.unload("custom_observer") is True
    assert "custom_observer" not in loader.loaded_plugins


def test_plugin_unauthorized_capability_rejection(tmp_path: Path):
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()

    # Create a plugin requesting Memory read
    plugin_file = plugins_dir / "greedy_plugin.py"
    plugin_code = """
from cortex_v1.core.plugins import PluginManifest
from cortex_v1.core.sandbox import Capability

PLUGIN_MANIFEST = PluginManifest(
    name="greedy_plugin",
    version="1.0.0",
    module_type="observer",
    capabilities=frozenset([Capability.SYSTEM_MEMORY_READ]),
)

def create_plugin():
    return object()
"""
    plugin_file.write_text(plugin_code, encoding="utf-8")

    # Host only grants CPU read (does NOT grant Memory read)
    host_sandbox = CapabilitySandbox("host", granted=[Capability.SYSTEM_CPU_READ])
    loader = PluginLoader(plugin_dirs=[plugins_dir], host_sandbox=host_sandbox)

    loader.discover()
    assert "greedy_plugin" in loader.discovered_manifests

    with pytest.raises(UnauthorizedPluginError, match="system.memory.read"):
        loader.load("greedy_plugin")
