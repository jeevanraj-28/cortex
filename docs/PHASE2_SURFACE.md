# Cortex Phase 2 Surface Inventory (`v0.2.0`)

This document records the exact, verified public API surface of Cortex Phase 2 (`core/events/**` and `core/detection/**`).
Generated in P3.0 as the authority for all Phase 3 storage, episode, timeline, and replay integrations.

---

## 1. `cortex_v1.core.events`

### Envelope (`src/cortex_v1/core/events/envelope.py`)
- `envelope.py:15` `class EventLane(str, Enum): CRITICAL = "critical"; METRIC = "metric"`
- `envelope.py:27` `class EventType(str, Enum): ...`
- `envelope.py:46` `EVENT_LANES: frozenset[EventLane]`
- `envelope.py:48` `EVENT_SCHEMA_VERSIONS: Mapping[EventType, int]`
- `envelope.py:64` `EVENT_PAYLOAD_TYPES: Mapping[EventType, type]`
- `envelope.py:76` `class RefKind(str, Enum): PROCESS = "process"; SOCKET = "socket"; SYSTEM = "system"; RESOURCE = "resource"`
- `envelope.py:84` `class ActorRef: kind: RefKind, identity: str, display_name: str`
- `envelope.py:97` `class ResourceRef: kind: RefKind, identity: str, display_name: str`
- `envelope.py:110` `class Completeness(str, Enum): COMPLETE = "complete"; PARTIAL = "partial"`
- `envelope.py:117` `class EventQuality: completeness: Completeness, source_observation_status: ObservationStatus, source_observation_quality: float, degradation_reasons: tuple[str, ...]`
- `envelope.py:136` `class Event(Generic[TPayload]): event_id: str, event_type: EventType, schema_version: int, lane: EventLane, occurred_at_utc: datetime, observed_at_utc: datetime, monotonic_ts: float, source_observation_ids: tuple[str, ...], actor: ActorRef | None, resource: ResourceRef | None, payload: TPayload, quality: EventQuality, coalesced_count: int`

### Payloads (`src/cortex_v1/core/events/payloads.py`)
- `payloads.py:17` `class ProcessStartedPayload: image_name: str, pid: int, create_time_epoch: float, parent_pid: int | None, username: str | None, command_line_available: int, command_line_hash: str | None`
- `payloads.py:35` `class ProcessExitedPayload: image_name: str, pid: int, exit_time_epoch: float, exit_code: int | None, exit_reason: str, observed_lifetime_seconds: float | None`
- `payloads.py:53` `class NetworkConnectionOpenedPayload: address_family: str, socket_type: str, local_address: str, remote_address: str, pid: int | None, process_create_time_epoch: float | None, image_name: str | None, attribution_reliable: bool`
- `payloads.py:73` `class NetworkConnectionClosedPayload: address_family: str, socket_type: str, local_address: str, remote_address: str, pid: int | None, process_create_time_epoch: float | None, image_name: str | None, duration_seconds: float | None, attribution_reliable: bool`
- `payloads.py:93` `class CpuThresholdCrossedPayload: direction: str, threshold_percent: float, actual_percent: float, consecutive_samples: int`
- `payloads.py:108` `class MemoryPressureChangedPayload: previous_state: str, new_state: str, available_bytes: int, total_bytes: int, commit_charge_percent: float | None`
- `payloads.py:126` `class DiskActivityChangedPayload: device: str, previous_state: str, new_state: str, read_bytes_per_sec: float | None, write_bytes_per_sec: float | None, window_seconds: float`

### Serialization (`src/cortex_v1/core/events/serialization.py`)
- `serialization.py:24` `def canonical_json(value: object) -> str`
- `serialization.py:46` `def fingerprint(obj: object) -> str`

### IDs (`src/cortex_v1/core/events/ids.py`)
- `ids.py:14` `CORTEX_ID_NAMESPACE: UUID`
- `ids.py:17` `class IdGenerator(Protocol): def next_event_id(self, event_type: EventType, occurred_at_utc: datetime, entropy_seed: str) -> str; def next_observation_id(self, observer_id: str, observed_at_utc: datetime, sequence: int) -> str`
- `ids.py:27` `class Uuid5IdGenerator: def next_event_id(self, event_type: EventType, occurred_at_utc: datetime, entropy_seed: str) -> str; def next_observation_id(self, observer_id: str, observed_at_utc: datetime, sequence: int) -> str`
- `ids.py:47` `class SequentialIdGenerator: def next_event_id(self, event_type: EventType, occurred_at_utc: datetime, entropy_seed: str) -> str; def next_observation_id(self, observer_id: str, observed_at_utc: datetime, sequence: int) -> str`

### Subscriber Queue (`src/cortex_v1/core/events/subscriber_queue.py`)
- `subscriber_queue.py:18` `class PutOutcome(str, Enum): DELIVERED = "delivered"; COALESCED = "coalesced"; DROPPED_QUEUE_FULL = "dropped_queue_full"; DROPPED_QUARANTINED = "dropped_quarantined"`
- `subscriber_queue.py:27` `class SubscriberQueue: def put(self, event: Event[Any]) -> PutOutcome; def get_nowait(self) -> Event[Any] | None; def record_success(self) -> None; def record_failure(self) -> bool`

### Event Bus (`src/cortex_v1/core/events/bus.py`)
- `bus.py:42` `class OverflowPolicy(str, Enum): BACKPRESSURE_THEN_QUARANTINE = "backpressure_then_quarantine"; COALESCE_THEN_DROP_OLDEST = "coalesce_then_drop_oldest"`
- `bus.py:49` `class SubscriptionOptions: subscriber_id: str, lanes: frozenset[EventLane], event_types: frozenset[EventType] | None, queue_maxsize: int, overflow_policy: OverflowPolicy, max_consecutive_failures: int`
- `bus.py:71` `class BusStatsSnapshot: events_published: Mapping[EventLane, int], events_delivered: Mapping[str, int], events_dropped: Mapping[str, int], events_coalesced: Mapping[str, int], events_in_queue: Mapping[str, int], queue_high_water: Mapping[str, int], handler_failures: Mapping[str, int], quarantined_subscribers: tuple[str, ...], backpressure_waits: int, backpressure_timeouts: int`
- `bus.py:87` `class BusStoppedError(Exception)`
- `bus.py:127` `class EventBus: def subscribe(self, options: SubscriptionOptions, handler: Callable[[Event[Any]], None]) -> None; def unsubscribe(self, subscriber_id: str) -> None; def publish(self, event: Event[Any], timeout_seconds: float = 0.5) -> bool; def start(self) -> None; def stop(self) -> None; def drain(self, timeout_seconds: float = 2.0) -> bool; def stats(self) -> BusStatsSnapshot`

### Metric Series (`src/cortex_v1/core/events/metric_series.py`)
- `metric_series.py:14` `class MetricSample: observation_id: str, monotonic_ts: float, observed_at_utc: datetime, value: float`
- `metric_series.py:26` `class MetricSeriesBuffer: def append(self, key: str, sample: MetricSample) -> None; def samples(self, key: str, window_seconds: float | None = None, min_monotonic: float | None = None) -> tuple[MetricSample, ...]; def latest(self, key: str) -> MetricSample | None; def stats(self, key: str, window_seconds: float | None = None) -> tuple[int, float, float] | None`

### Promoters (`src/cortex_v1/core/events/promoters/`)
- `promoters/base.py:19` `class SamplePromoter(Protocol): def can_promote(self, result: ObservationResult[Any]) -> bool; def promote(self, result: ObservationResult[Any]) -> tuple[Event[Any], ...]; def reset(self) -> None`
- `promoters/cpu.py:29` `class CpuPromoter: def promote(self, result: ObservationResult[Any]) -> tuple[Event[CpuThresholdCrossedPayload], ...]; def reset(self) -> None`
- `promoters/memory.py:28` `class MemoryPromoter: def promote(self, result: ObservationResult[Any]) -> tuple[Event[MemoryPressureChangedPayload], ...]; def reset(self) -> None`
- `promoters/process.py:29` `class ProcessPromoter: def promote(self, result: ObservationResult[Any]) -> tuple[Event[ProcessStartedPayload | ProcessExitedPayload], ...]; def reset(self) -> None`
- `promoters/network.py:30` `class NetworkPromoter: def promote(self, result: ObservationResult[Any]) -> tuple[Event[NetworkConnectionOpenedPayload | NetworkConnectionClosedPayload], ...]; def reset(self) -> None`
- `promoters/disk.py:31` `class DiskPromoter: def promote(self, result: ObservationResult[Any]) -> tuple[Event[DiskActivityChangedPayload], ...]; def reset(self) -> None`

### Pipeline (`src/cortex_v1/core/events/pipeline.py`)
- `pipeline.py:28` `class EventPromotionPipeline: def handle_result(self, result: ObservationResult[Any]) -> None; def promote_only(self, result: ObservationResult[Any]) -> tuple[Event[Any], ...]; def reset(self) -> None`

### Ring Buffers (`src/cortex_v1/core/events/buffers.py`)
- `buffers.py:18` `class EventRingBuffer: def append(self, event: Event[Any]) -> None; def recent(self, *, limit: int | None = None, lane: EventLane | None = None, event_type: EventType | None = None) -> tuple[Event[Any], ...]; def stats(self) -> Mapping[str, int]; def clear(self) -> None`
- `buffers.py:53` `class DetectionRingBuffer: def append(self, detection: Detection) -> None; def recent(self, *, limit: int | None = None, severity: Severity | None = None, rule_id: str | None = None) -> tuple[Detection, ...]; def stats(self) -> Mapping[str, int]; def clear(self) -> None`

---

## 2. `cortex_v1.core.detection`

### Contracts (`src/cortex_v1/core/detection/contracts.py`)
- `contracts.py:18` `class Severity(str, Enum): INFO = "info"; LOW = "low"; MEDIUM = "medium"; HIGH = "high"`
- `contracts.py:28` `class Confidence(str, Enum): LOW = "low"; MEDIUM = "medium"; HIGH = "high"`
- `contracts.py:38` `class EvidenceKind(str, Enum): OBSERVATION = "observation"; EVENT = "event"; METRIC_SAMPLE = "metric_sample"`
- `contracts.py:45` `class EvidenceRef: kind: EvidenceKind, identifier: str`
- `contracts.py:56` `class Detection: detection_id: str, rule_id: str, rule_version: str, scope_key: str, detected_at_utc: datetime, window_start_utc: datetime, window_end_utc: datetime, severity: Severity, confidence: Confidence, summary: str, evidence: tuple[EvidenceRef, ...], evidence_truncated: bool, limitations: tuple[str, ...], recurrence_count: int, first_seen_utc: datetime, last_seen_utc: datetime`

### Engine & Window (`src/cortex_v1/core/detection/`)
- `engine.py:27` `class Detector(Protocol): rule_id: str; rule_version: str; def evaluate(self, window: EventWindow, series: MetricSeriesBuffer, now_utc: datetime) -> tuple[Detection, ...]`
- `engine.py:39` `class DetectionSuppressor(Protocol): def admit(self, detection: Detection) -> tuple[Detection, ...]`
- `engine.py:45` `class DetectionEngine: def handle_event(self, event: Event[Any]) -> tuple[Detection, ...]; def stats(self) -> Mapping[str, Any]`
- `window.py:18` `class EventWindow: def add(self, event: Event[Any]) -> None; def events(self, *, event_type: EventType | None = None, lane: EventLane | None = None) -> tuple[Event[Any], ...]; def clear(self) -> None; def count(self) -> int`

### Rules (`src/cortex_v1/core/detection/rules/`)
- `rules/base.py:9` `def generate_rule_detection_id(rule_id: str, scope_key: str, detected_at_utc: datetime, evidence_ids: tuple[str, ...]) -> str`
- `rules/rapid_spawn.py:23` `class RapidProcessSpawnRule: def evaluate(self, window: EventWindow, series: MetricSeriesBuffer, now_utc: datetime) -> tuple[Detection, ...]`
- `rules/short_lived.py:24` `class ShortLivedProcessStormRule: def evaluate(self, window: EventWindow, series: MetricSeriesBuffer, now_utc: datetime) -> tuple[Detection, ...]`
- `rules/spike.py:22` `class MetricSpikeRule: def evaluate(self, window: EventWindow, series: MetricSeriesBuffer, now_utc: datetime) -> tuple[Detection, ...]`
- `rules/conn_surge.py:24` `class ConnectionSurgeRule: def evaluate(self, window: EventWindow, series: MetricSeriesBuffer, now_utc: datetime) -> tuple[Detection, ...]`
- `rules/flapping.py:25` `class ThresholdFlappingRule: def evaluate(self, window: EventWindow, series: MetricSeriesBuffer, now_utc: datetime) -> tuple[Detection, ...]`
- `rules/pressure_comb.py:22` `class PressureCombinationRule: def evaluate(self, window: EventWindow, series: MetricSeriesBuffer, now_utc: datetime) -> tuple[Detection, ...]`

### Suppression (`src/cortex_v1/core/detection/suppression.py`)
- `suppression.py:26` `class AlertStormSuppressor: def admit(self, detection: Detection) -> tuple[Detection, ...]; def flush_expired(self, now_utc: datetime) -> tuple[Detection, ...]; def stats(self) -> Mapping[str, int]`
