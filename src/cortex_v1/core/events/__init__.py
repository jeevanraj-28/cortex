"""Cortex Phase 2 — Event backbone package.

Contains event envelope, typed payloads, canonical serialization,
deterministic ID generation, bounded two-lane event bus, observation-to-event promoters,
and promotion pipeline.
"""
from __future__ import annotations

from cortex_v1.core.events.buffers import (
    DetectionRingBuffer,
    EventRingBuffer,
)
from cortex_v1.core.events.bus import (
    BusStatsSnapshot,
    BusStoppedError,
    EventBus,
    OverflowPolicy,
    SubscriptionOptions,
)
from cortex_v1.core.events.envelope import (
    EVENT_LANES,
    EVENT_PAYLOAD_TYPES,
    EVENT_SCHEMA_VERSIONS,
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
    ResourceRef,
)
from cortex_v1.core.events.ids import (
    CORTEX_ID_NAMESPACE,
    IdGenerator,
    SequentialIdGenerator,
    Uuid5IdGenerator,
)
from cortex_v1.core.events.metric_series import (
    MetricSample,
    MetricSeriesBuffer,
)
from cortex_v1.core.events.payloads import (
    CpuThresholdCrossedPayload,
    DiskActivityChangedPayload,
    MemoryPressureChangedPayload,
    NetworkConnectionClosedPayload,
    NetworkConnectionOpenedPayload,
    ProcessExitedPayload,
    ProcessStartedPayload,
)
from cortex_v1.core.events.pipeline import (
    EventPromotionPipeline,
)
from cortex_v1.core.events.promoters import (
    CpuPromoter,
    DiskPromoter,
    MemoryPromoter,
    NetworkPromoter,
    ProcessPromoter,
    SamplePromoter,
)
from cortex_v1.core.events.serialization import (
    canonical_json,
    fingerprint,
)
from cortex_v1.core.events.subscriber_queue import (
    PutOutcome,
    SubscriberQueue,
)

__all__ = [
    # envelope
    "EventLane",
    "EventType",
    "EVENT_LANES",
    "EVENT_SCHEMA_VERSIONS",
    "EVENT_PAYLOAD_TYPES",
    "RefKind",
    "ActorRef",
    "ResourceRef",
    "Completeness",
    "EventQuality",
    "Event",
    # payloads
    "ProcessStartedPayload",
    "ProcessExitedPayload",
    "NetworkConnectionOpenedPayload",
    "NetworkConnectionClosedPayload",
    "CpuThresholdCrossedPayload",
    "MemoryPressureChangedPayload",
    "DiskActivityChangedPayload",
    # serialization
    "canonical_json",
    "fingerprint",
    # ids
    "CORTEX_ID_NAMESPACE",
    "IdGenerator",
    "Uuid5IdGenerator",
    "SequentialIdGenerator",
    # subscriber queue
    "PutOutcome",
    "SubscriberQueue",
    # bus
    "OverflowPolicy",
    "SubscriptionOptions",
    "BusStatsSnapshot",
    "BusStoppedError",
    "EventBus",
    # metric series
    "MetricSample",
    "MetricSeriesBuffer",
    # promoters
    "SamplePromoter",
    "CpuPromoter",
    "MemoryPromoter",
    "ProcessPromoter",
    "NetworkPromoter",
    "DiskPromoter",
    # pipeline
    "EventPromotionPipeline",
    # buffers
    "EventRingBuffer",
    "DetectionRingBuffer",
]
