import pytest

from cortex_v1.core.sandbox import (
    Capability,
    CapabilitySandbox,
    PermissionPolicy,
)


def test_capability_enum_coercion():
    assert Capability.from_str("system.cpu.read") == Capability.SYSTEM_CPU_READ
    assert Capability.from_str(Capability.SYSTEM_MEMORY_READ) == Capability.SYSTEM_MEMORY_READ

    with pytest.raises(ValueError, match="Unknown capability"):
        Capability.from_str("invalid.capability.name")


def test_capability_sandbox_grant_revoke():
    sandbox = CapabilitySandbox(module_name="test_mod", granted=[Capability.SYSTEM_CPU_READ])

    assert sandbox.has_capability(Capability.SYSTEM_CPU_READ)
    assert not sandbox.has_capability(Capability.SYSTEM_MEMORY_READ)

    sandbox.grant(Capability.SYSTEM_MEMORY_READ, Capability.EVENTS_EMIT)
    assert sandbox.has_capability(Capability.SYSTEM_MEMORY_READ)
    assert sandbox.has_capability(Capability.EVENTS_EMIT)

    sandbox.revoke(Capability.SYSTEM_CPU_READ)
    assert not sandbox.has_capability(Capability.SYSTEM_CPU_READ)


def test_assert_capability_enforcement():
    sandbox = CapabilitySandbox(module_name="cpu_observer", granted=[Capability.SYSTEM_CPU_READ])

    # Authorized
    sandbox.assert_capability(Capability.SYSTEM_CPU_READ)

    # Unauthorized
    with pytest.raises(PermissionError, match="lacks required capability: 'system.memory.read'"):
        sandbox.assert_capability(Capability.SYSTEM_MEMORY_READ, operation="read_ram")


def test_permission_policy_profiles():
    cpu_caps = PermissionPolicy.for_profile("cpu_observer")
    assert Capability.SYSTEM_CPU_READ in cpu_caps
    assert Capability.SYSTEM_INFO_READ in cpu_caps
    assert Capability.SYSTEM_MEMORY_READ not in cpu_caps

    core_caps = PermissionPolicy.for_profile("core")
    assert Capability.SYSTEM_CPU_READ in core_caps
    assert Capability.SYSTEM_MEMORY_READ in core_caps
    assert Capability.DIAGNOSTICS_RUN in core_caps
