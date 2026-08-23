# Phase 3 Public Surface Inventory

This document provides the authoritative inventory of public symbols, contracts, dataclasses, and methods exported by the Phase 1–3 foundation for consumption by Phase 4.

---

## 1. Core Contracts (`src/cortex_v1/core/contracts.py`)

- `src/cortex_v1/core/contracts.py:18` `class ObservationStatus(StrEnum): SUCCESS = 'success', PARTIAL = 'partial', ERROR = 'error', TIMEOUT = 'timeout', PERMISSION_DENIED = 'permission_denied', RATE_LIMITED = 'rate_limited', CAPABILITY_UNAVAILABLE = 'capability_unavailable'`
- `src/cortex_v1/core/contracts.py:29` `class CapabilityStatus(StrEnum): SUPPORTED = 'supported', DEGRADED = 'degraded', UNSUPPORTED = 'unsupported', REQUIRES_ELEVATION = 'requires_elevation'`
- `src/cortex_v1/core/contracts.py:40` `class ObservationQuality: (completeness: Completeness, source_status: ObservationStatus, sampling_interval_seconds: float | None, notes: tuple[str, ...]) -> None`
- `src/cortex_v1/core/contracts.py:53` `class ObservationResult[T]: (observation_id: str, observer_name: str, observer_version: str, status: ObservationStatus, observed_at_utc: datetime, monotonic_ts: float, quality: ObservationQuality, snapshot: T | None, error_code: str | None, error_message: str | None, sample_count: int, omitted_metrics: tuple[str, ...]) -> None`

---

## 2. Detection Contracts (`src/cortex_v1/core/detection/contracts.py`)

- `src/cortex_v1/core/detection/contracts.py:18` `class Severity(StrEnum): CRITICAL = 'critical', HIGH = 'high', MEDIUM = 'medium', LOW = 'low', INFO = 'info'`
- `src/cortex_v1/core/detection/contracts.py:27` `class Confidence(StrEnum): HIGH = 'high', MEDIUM = 'medium', LOW = 'low'`
- `src/cortex_v1/core/detection/contracts.py:36` `class EvidenceKind(StrEnum): EVENT = 'event', OBSERVATION = 'observation', METRIC_SERIES = 'metric_series'`
- `src/cortex_v1/core/detection/contracts.py:43` `class EvidenceRef: (kind: EvidenceKind, identifier: str) -> None`
- `src/cortex_v1/core/detection/contracts.py:55` `class Detection: (detection_id: str, rule_id: str, rule_version: str, scope_key: str, detected_at_utc: datetime, window_start_utc: datetime, window_end_utc: datetime, severity: Severity, confidence: Confidence, summary: str, evidence: tuple[EvidenceRef, ...], evidence_truncated: bool, limitations: tuple[str, ...], recurrence_count: int, first_seen_utc: datetime, last_seen_utc: datetime) -> None`

---

## 3. Storage Contracts (`src/cortex_v1/core/storage/contracts.py`)

- `src/cortex_v1/core/storage/contracts.py:17` `class StorageState(StrEnum): HEALTHY = 'healthy', DEGRADED = 'degraded', STOPPED = 'stopped'`
- `src/cortex_v1/core/storage/contracts.py:26` `class RetentionClass(StrEnum): OBSERVATION_PAYLOADS = 'observation_payloads', OBSERVATIONS = 'observations', EVENTS = 'events', DETECTIONS = 'detections', EPISODES = 'episodes', HEALTH_METRICS = 'health_metrics'`
- `src/cortex_v1/core/storage/contracts.py:34` `class ResolutionReason(StrEnum): RETENTION_PRUNED = 'retention_pruned', SCHEMA_MIGRATED = 'schema_migrated', UNKNOWN = 'unknown'`
- `src/cortex_v1/core/storage/contracts.py:42` `class ResolvedReference: (kind: str, identifier: str, resolved: bool, reason: ResolutionReason) -> None`

---

## 4. Episode Contracts (`src/cortex_v1/core/episodes/contracts.py`)

- `src/cortex_v1/core/episodes/contracts.py:20` `class EpisodeState(StrEnum): OPEN = 'open', CLOSED = 'closed'`
- `src/cortex_v1/core/episodes/contracts.py:27` `class EpisodeCloseReason(StrEnum): QUIESCENCE = 'quiescence', MAX_DURATION = 'max_duration', ACTOR_TERMINAL = 'actor_terminal', CAPACITY = 'capacity', PROCESS_RESTART = 'process_restart', MERGED = 'merged'`
- `src/cortex_v1/core/episodes/contracts.py:37` `class CorrelationKind(StrEnum): ACTOR = 'actor', RESOURCE = 'resource', RULE = 'rule'`
- `src/cortex_v1/core/episodes/contracts.py:50` `class CorrelationKey: (kind: CorrelationKind, identity: str) -> None`
- `src/cortex_v1/core/episodes/contracts.py:61` `class Episode: (episode_id: str, episode_version: int, correlation_key: CorrelationKey, state: EpisodeState, opened_at_utc: datetime, last_activity_at_utc: datetime, closed_at_utc: datetime | None, close_reason: EpisodeCloseReason | None, merged_into_episode_id: str | None, continues_from_episode_id: str | None, primary_actor: ActorRef | None, actors: tuple[ActorRef, ...], event_ids: tuple[str, ...], event_ids_truncated: bool, event_count: int, detection_ids: tuple[str, ...], detection_count: int, completeness: Completeness, confidence: Confidence, summary: str, observed_effects: tuple[str, ...], missing_evidence: tuple[str, ...], contrary_evidence: tuple[str, ...]) -> None`

---

## 5. Timeline Contracts & Queries (`src/cortex_v1/core/timeline/`)

- `src/cortex_v1/core/timeline/contracts.py:33` `class RetentionCoverage: (earliest_retained_utc: datetime | None, latest_retained_utc: datetime | None, requested_from_utc: datetime, requested_to_utc: datetime, fully_covered: bool, uncovered_reason: str | None) -> None`
- `src/cortex_v1/core/timeline/contracts.py:60` `class TimelineItem: (item_id: str, item_kind: str, occurred_at_utc: datetime, event_type: str | None, actor_identity: str | None, actor_display_name: str | None, summary: str, episode_id: str | None, details: Mapping[str, Any]) -> None`
- `src/cortex_v1/core/timeline/contracts.py:81` `class TimelinePage: (items: tuple[TimelineItem, ...], coverage: RetentionCoverage, next_cursor: str | None, total_estimated: int | None) -> None`
- `src/cortex_v1/core/timeline/contracts.py:91` `class EpisodeSimilarityBand(StrEnum): STRONG = 'strong', MODERATE = 'moderate', WEAK = 'weak'`
- `src/cortex_v1/core/timeline/contracts.py:99` `class EpisodeSimilarity: (episode_id: str, score: int, band: EpisodeSimilarityBand, primary_actor_match: bool, event_type_jaccard_score: int, shared_rules_score: int, duration_bucket_score: int) -> None`
- `src/cortex_v1/core/timeline/contracts.py:116` `class RecurrenceAnswer: (answer: Literal['yes', 'no_within_retention', 'unknown_insufficient_coverage'], occurrence_count: int, first_seen_utc: datetime | None, last_seen_utc: datetime | None, coverage: RetentionCoverage) -> None`
- `src/cortex_v1/core/timeline/queries.py:58` `class TimelineEngine: (config: StorageConfig, storage_engine: StorageEngine) -> None`
  - `TimelineEngine.what_happened(from_utc: datetime, to_utc: datetime, limit: int = 50, cursor: str | None = None, event_type: str | None = None, actor_identity: str | None = None) -> TimelinePage`
  - `TimelineEngine.what_changed_before(anchor_utc: datetime, lookback_seconds: float = 300.0, limit: int = 50) -> TimelinePage`
  - `TimelineEngine.activity_for_actor(actor_identity: str, from_utc: datetime, to_utc: datetime, limit: int = 50, cursor: str | None = None) -> TimelinePage`
  - `TimelineEngine.similar_episodes(episode_id: str, limit: int = 10) -> tuple[EpisodeSimilarity, ...]`
  - `TimelineEngine.has_happened_before(rule_id: str, scope_key: str, lookback_seconds: float = 604800.0) -> RecurrenceAnswer`

---

## 6. Replay Subsystem (`src/cortex_v1/core/timeline/replay*`)

- `src/cortex_v1/core/timeline/replay_contracts.py:19` `class SchemaDriftError(Exception)`
- `src/cortex_v1/core/timeline/replay_contracts.py:30` `class ReplayRequest: (from_utc: datetime, to_utc: datetime, detector_config_fingerprint: str, allow_schema_drift: bool = False) -> None`
- `src/cortex_v1/core/timeline/replay_contracts.py:53` `class ReplayResult: (events_replayed: int, detections_produced: tuple[Detection, ...], episodes_produced: tuple[Episode, ...], matched_stored_detection_ids: tuple[str, ...], unmatched_stored_detection_ids: tuple[str, ...], new_detection_ids: tuple[str, ...], schema_versions_seen: tuple[int, ...], drift_notes: tuple[str, ...], coverage: RetentionCoverage, output_fingerprint: str) -> None`
- `src/cortex_v1/core/timeline/replay.py:87` `class StoredEvidenceReplayEngine: (db_path: Path | str, episode_config: EpisodeConfig | None = None) -> None`
  - `StoredEvidenceReplayEngine.replay(request: ReplayRequest) -> ReplayResult`

---

## 7. Self-Monitoring Subsystem (`src/cortex_v1/core/selfmon/`)

- `src/cortex_v1/core/selfmon/contracts.py:26` `class SelfIdentity: (pid: int, create_time_epoch: float, identity: str) -> None`
- `src/cortex_v1/core/selfmon/contracts.py:54` `class SelfMetricsSnapshot: (captured_at_utc: datetime, process_cpu_percent: float | None, process_rss_bytes: int | None, thread_count: int | None, open_file_count: int | None, scheduler_drift_seconds: float | None, bus_queue_depth: int, bus_dropped_total: int, storage_state: StorageState, storage_queue_depth: int, storage_write_latency_p50_ms: float | None, storage_write_latency_p95_ms: float | None, database_size_bytes: int | None, wal_size_bytes: int | None, open_episode_count: int, notes: tuple[str, ...]) -> None`
- `src/cortex_v1/core/selfmon/recursion_guard.py:16` `class RecursionGuard: (self_identity: SelfIdentity) -> None`
  - `RecursionGuard.is_self(actor_identity: str | None) -> bool`
  - `RecursionGuard.record_suppression() -> None`
  - `RecursionGuard.suppressed_count() -> int`
- `src/cortex_v1/core/selfmon/collector.py:33` `class SelfMonCollector: (self_identity: SelfIdentity, metrics_reader: SelfMetricsReader, storage_engine: StorageEngine | None = None, clock: Clock | None = None, min_interval_seconds: float = 10.0) -> None`

---

## 8. Event Envelope & Types (`src/cortex_v1/core/events/envelope.py`)

- `src/cortex_v1/core/events/envelope.py:50` `class EventLane(StrEnum): CRITICAL = 'critical', METRIC = 'metric'`
- `src/cortex_v1/core/events/envelope.py:57` `class EventType(StrEnum): PROCESS_STARTED = 'process.started', PROCESS_EXITED = 'process.exited', PROCESS_MEMORY_PRESSURE = 'process.memory.pressure', NETWORK_CONNECTION_OPENED = 'network.connection.opened', NETWORK_CONNECTION_CLOSED = 'network.connection.closed', CPU_THRESHOLD_CROSSED = 'cpu.threshold.crossed', MEMORY_PRESSURE_CHANGED = 'memory.pressure.changed', DISK_ACTIVITY_CHANGED = 'disk.activity.changed'`
- `src/cortex_v1/core/events/envelope.py:109` `class RefKind(StrEnum): PROCESS = 'process', NETWORK_ENDPOINT = 'network_endpoint', HARDWARE_METRIC = 'hardware_metric', SYSTEM = 'system'`
- `src/cortex_v1/core/events/envelope.py:119` `class ActorRef: (kind: RefKind, identity: str, display_name: str | None) -> None`
- `src/cortex_v1/core/events/envelope.py:132` `class ResourceRef: (kind: RefKind, identity: str, display_name: str | None) -> None`
- `src/cortex_v1/core/events/envelope.py:146` `class Completeness(StrEnum): COMPLETE = 'complete', DEGRADED = 'degraded'`
- `src/cortex_v1/core/events/envelope.py:154` `class EventQuality: (completeness: Completeness, source_status: ObservationStatus, sampling_interval_seconds: float | None, notes: tuple[str, ...]) -> None`
- `src/cortex_v1/core/events/envelope.py:183` `class Event[TPayload]: (event_id: str, event_type: EventType, schema_version: int, lane: EventLane, occurred_at_utc: datetime, observed_at_utc: datetime, monotonic_ts: float, source_observation_ids: tuple[str, ...], actor: ActorRef | None, resource: ResourceRef | None, payload: TPayload, quality: EventQuality, coalesced_count: int) -> None`

---

## 9. Clock & Random Primitives (`src/cortex_v1/core/clock.py`)

- `src/cortex_v1/core/clock.py:27` `class Clock(Protocol): def now_utc_iso(self) -> str; def monotonic(self) -> float`
- `src/cortex_v1/core/clock.py:47` `class SystemClock: () -> None`
- `src/cortex_v1/core/clock.py:64` `class ManualClock: (start_monotonic: float = 1000.0) -> None`
- `src/cortex_v1/core/clock.py:144` `class RandomGenerator(Protocol): def uniform(self, a: float, b: float) -> float; def randint(self, a: int, b: int) -> int`
- `src/cortex_v1/core/clock.py:152` `class SystemRandom: (seed: int | None = None) -> None`
- `src/cortex_v1/core/clock.py:162` `class DeterministicRandom: (fixed_ratio: float = 0.5) -> None`
