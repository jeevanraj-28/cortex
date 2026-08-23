"""Deterministic identity-derived correlation key derivation."""
from __future__ import annotations

from cortex_v1.core.episodes.contracts import CorrelationKey, CorrelationKind
from cortex_v1.core.events.envelope import Event, RefKind

__all__ = ["derive_correlation_key"]


def derive_correlation_key(event: Event) -> CorrelationKey:
    """Derive correlation key strictly from identity and never from timestamps.

    Mapping table (§F.10):
    - process.*                                -> actor:{process_identity}
    - network.* with attribution available    -> actor:{process_identity}
    - network.* without attribution           -> resource:{nic_name or remote_endpoint}
    - cpu.*                                    -> system:cpu
    - memory.*                                 -> system:memory
    - disk.*                                   -> resource:{volume_id}
    """
    type_str = event.event_type.value

    if type_str.startswith("process."):
        if event.actor is not None and event.actor.identity:
            return CorrelationKey(kind=CorrelationKind.ACTOR, identity=event.actor.identity)
        return CorrelationKey(kind=CorrelationKind.ACTOR, identity="unknown")

    if type_str.startswith("network."):
        if event.actor is not None and event.actor.kind == RefKind.PROCESS and event.actor.identity:
            return CorrelationKey(kind=CorrelationKind.ACTOR, identity=event.actor.identity)
        if event.resource is not None and event.resource.identity:
            return CorrelationKey(kind=CorrelationKind.RESOURCE, identity=event.resource.identity)
        return CorrelationKey(kind=CorrelationKind.RESOURCE, identity="unknown")

    if type_str.startswith("cpu."):
        return CorrelationKey(kind=CorrelationKind.SYSTEM, identity="cpu")

    if type_str.startswith("memory."):
        return CorrelationKey(kind=CorrelationKind.SYSTEM, identity="memory")

    if type_str.startswith("disk."):
        if event.resource is not None and event.resource.identity:
            return CorrelationKey(kind=CorrelationKind.RESOURCE, identity=event.resource.identity)
        return CorrelationKey(kind=CorrelationKind.RESOURCE, identity="disk")

    # Generic fallback based on identity
    if event.actor is not None and event.actor.identity:
        return CorrelationKey(kind=CorrelationKind.ACTOR, identity=event.actor.identity)
    if event.resource is not None and event.resource.identity:
        return CorrelationKey(kind=CorrelationKind.RESOURCE, identity=event.resource.identity)
    return CorrelationKey(kind=CorrelationKind.SYSTEM, identity=type_str)
