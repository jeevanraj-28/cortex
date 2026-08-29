"""Cortex bootstrap module.

Initializes configuration, logging, sandboxes, adapters, clock, scheduler, observers,
event bus, promotion pipeline, detectors, ring buffers, storage engine, episode engine,
persistence subscriber, recursion guard, and self-monitoring.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cortex_v1.core.adapters import (
    MockSelfMetricsReader,
    MockSystemAdapter,
    PsutilSelfMetricsReader,
    PsutilSystemAdapter,
    SelfMetricsReader,
    SystemAdapter,
)
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock, RandomGenerator, SystemClock, SystemRandom
from cortex_v1.core.configuration import AppConfiguration, EpisodeConfig, StorageConfig
from cortex_v1.core.detection.engine import DetectionEngine
from cortex_v1.core.detection.rules import (
    ConnectionSurgeRule,
    MetricSpikeRule,
    PressureCombinationRule,
    RapidProcessSpawnRule,
    ShortLivedProcessStormRule,
    ThresholdFlappingRule,
)
from cortex_v1.core.detection.suppression import AlertStormSuppressor
from cortex_v1.core.detection.window import EventWindow
from cortex_v1.core.di import DependencyContainer, get_container
from cortex_v1.core.episodes.engine import EpisodeEngine
from cortex_v1.core.episodes.recovery import close_orphaned_open_episodes
from cortex_v1.core.events.buffers import DetectionRingBuffer, EventRingBuffer
from cortex_v1.core.events.bus import (
    EventBus,
    OverflowPolicy,
    SubscriptionOptions,
)
from cortex_v1.core.events.envelope import Event, EventLane
from cortex_v1.core.events.ids import IdGenerator, Uuid5IdGenerator
from cortex_v1.core.events.metric_series import MetricSeriesBuffer
from cortex_v1.core.events.pipeline import EventPromotionPipeline
from cortex_v1.core.logging import setup_logging
from cortex_v1.core.observers import (
    CpuObserver,
    DiskObserver,
    MemoryObserver,
    NetworkObserver,
    ProcessObserver,
)
from cortex_v1.core.plugins import PluginLoader
from cortex_v1.core.sandbox import Capability, CapabilitySandbox, PermissionPolicy
from cortex_v1.core.scheduler import ObservationScheduler
from cortex_v1.core.selfmon.collector import SelfMonCollector
from cortex_v1.core.selfmon.recursion_guard import RecursionGuard
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.persistence_subscriber import PersistenceSubscriber
from cortex_v1.core.storage.repositories.episodes import EpisodeRepository
from cortex_v1.core.timeline.queries import TimelineEngine

__all__ = [
    "CortexApplication",
    "create_app",
]


class CortexApplication:
    """Main Cortex application coordinator.

    Coordinates core foundation services: configuration, logging, DI,
    capability sandboxing, system adapters, probe, scheduler, observers,
    event bus, detection engine, storage engine, episode engine,
    recursion guard, and timeline engine.
    """

    def __init__(
        self,
        config: AppConfiguration,
        container: DependencyContainer,
        sandbox: CapabilitySandbox,
        system_adapter: SystemAdapter,
        probe: CapabilityProbe,
        clock: Clock,
        scheduler: ObservationScheduler,
        plugin_loader: PluginLoader,
        logger: logging.Logger,
        event_bus: EventBus,
        event_buffer: EventRingBuffer,
        detection_buffer: DetectionRingBuffer,
        promotion_pipeline: EventPromotionPipeline,
        detection_engine: DetectionEngine,
        suppressor: AlertStormSuppressor,
        storage_engine: StorageEngine,
        episode_engine: EpisodeEngine,
        episode_repository: EpisodeRepository,
        persistence_subscriber: PersistenceSubscriber,
        recursion_guard: RecursionGuard,
        selfmon_collector: SelfMonCollector,
        timeline_engine: TimelineEngine,
        api_server: Any = None,
    ) -> None:
        self._config = config
        self._container = container
        self._sandbox = sandbox
        self._system_adapter = system_adapter
        self._probe = probe
        self._clock = clock
        self._scheduler = scheduler
        self._plugin_loader = plugin_loader
        self._logger = logger
        self._event_bus = event_bus
        self._event_buffer = event_buffer
        self._detection_buffer = detection_buffer
        self._pipeline = promotion_pipeline
        self._detection_engine = detection_engine
        self._suppressor = suppressor
        self._storage_engine = storage_engine
        self._episode_engine = episode_engine
        self._episode_repository = episode_repository
        self._persistence_subscriber = persistence_subscriber
        self._recursion_guard = recursion_guard
        self._selfmon_collector = selfmon_collector
        self._timeline_engine = timeline_engine
        self._api_server = api_server
        self._initialized: bool = False
        self._running: bool = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None

    @property
    def api_server(self) -> Any:
        return self._api_server

    @property
    def config(self) -> AppConfiguration:
        return self._config

    @property
    def container(self) -> DependencyContainer:
        return self._container

    @property
    def sandbox(self) -> CapabilitySandbox:
        return self._sandbox

    @property
    def system_adapter(self) -> SystemAdapter:
        return self._system_adapter

    @property
    def probe(self) -> CapabilityProbe:
        return self._probe

    @property
    def clock(self) -> Clock:
        return self._clock

    @property
    def scheduler(self) -> ObservationScheduler:
        return self._scheduler

    @property
    def plugin_loader(self) -> PluginLoader:
        return self._plugin_loader

    @property
    def logger(self) -> logging.Logger:
        return self._logger

    @property
    def event_bus(self) -> EventBus:
        return self._event_bus

    @property
    def event_buffer(self) -> EventRingBuffer:
        return self._event_buffer

    @property
    def detection_buffer(self) -> DetectionRingBuffer:
        return self._detection_buffer

    @property
    def promotion_pipeline(self) -> EventPromotionPipeline:
        return self._pipeline

    @property
    def detection_engine(self) -> DetectionEngine:
        return self._detection_engine

    @property
    def suppressor(self) -> AlertStormSuppressor:
        return self._suppressor

    @property
    def storage_engine(self) -> StorageEngine:
        return self._storage_engine

    @property
    def episode_engine(self) -> EpisodeEngine:
        return self._episode_engine

    @property
    def episode_repository(self) -> EpisodeRepository:
        return self._episode_repository

    @property
    def persistence_subscriber(self) -> PersistenceSubscriber:
        return self._persistence_subscriber

    @property
    def recursion_guard(self) -> RecursionGuard:
        return self._recursion_guard

    @property
    def selfmon_collector(self) -> SelfMonCollector:
        return self._selfmon_collector

    @property
    def timeline_engine(self) -> TimelineEngine:
        return self._timeline_engine

    @property
    def is_running(self) -> bool:
        return self._running

    def initialize(self) -> None:
        """Initialize all foundation modules and run probe."""
        if self._initialized:
            return

        self._logger.info("Initializing Cortex v1.0 foundation")
        self._config.ensure_directories()

        # Probe host capabilities
        self._probe.probe_all()

        if self._config.enable_plugin_loading:
            specs = self._plugin_loader.discover()
            self._logger.debug(f"Discovered {len(specs)} plugin(s)")

        # Start storage engine & run crash-recovery for orphaned open episodes
        self._storage_engine.start()
        now_dt = datetime.fromisoformat(self._clock.now_utc_iso())
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=UTC)
        closed_units = close_orphaned_open_episodes(
            repo=self._episode_repository,
            db_path=self._storage_engine._config.database_path,
            now_utc=now_dt,
        )

        if closed_units:
            self._logger.info(f"Startup recovery: closed {len(closed_units)} orphaned open episode(s)")
            for u in closed_units:
                self._storage_engine.submit(u)


        self._initialized = True
        self._logger.info("Cortex foundation initialized successfully")

    def start(self) -> None:
        """Start the Cortex runtime."""
        if not self._initialized:
            self.initialize()

        if self._running:
            return

        if self._storage_engine._writer is None:
            self._storage_engine.start()

        if self._api_server is not None:
            self._api_server.start()

        # Start dedicated background asyncio loop for event bus and observer scheduler
        loop_ready = threading.Event()
        self._loop = asyncio.new_event_loop()

        def _run_event_loop() -> None:
            assert self._loop is not None
            asyncio.set_event_loop(self._loop)
            loop_ready.set()
            self._loop.run_forever()

        self._loop_thread = threading.Thread(
            target=_run_event_loop,
            name="cortex-async-loop",
            daemon=True,
        )
        self._loop_thread.start()
        loop_ready.wait(timeout=5.0)

        # Schedule and start event bus consumers and observer loops
        try:
            future_bus = asyncio.run_coroutine_threadsafe(self._event_bus.start(), self._loop)
            future_bus.result(timeout=5.0)
            future_sched = asyncio.run_coroutine_threadsafe(self._scheduler.start(), self._loop)
            future_sched.result(timeout=5.0)
        except Exception as exc:
            self._logger.error(f"Failed to start async event bus or scheduler: {exc}", exc_info=True)
            self.stop()
            raise

        self._running = True
        self._logger.info("Cortex application runtime started")

    def stop(self) -> None:
        """Gracefully stop the Cortex runtime."""
        if not self._running:
            return

        self._logger.info("Stopping Cortex application...")

        # 1. Stop observation scheduler on the event loop (halts new observations)
        if self._loop is not None and self._loop.is_running():
            try:
                future_stop_sched = asyncio.run_coroutine_threadsafe(self._scheduler.stop(), self._loop)
                future_stop_sched.result(timeout=5.0)
            except Exception as exc:
                self._logger.warning(f"Error stopping observation scheduler: {exc}")

            # 2. Drain event bus (delivers all queued events to subscriber)
            try:
                future_drain = asyncio.run_coroutine_threadsafe(self._event_bus.drain(timeout=5.0), self._loop)
                future_drain.result(timeout=5.0)
            except Exception as exc:
                self._logger.warning(f"Error draining event bus: {exc}")

            # 3. Stop event bus consumers
            try:
                future_stop_bus = asyncio.run_coroutine_threadsafe(self._event_bus.stop(), self._loop)
                future_stop_bus.result(timeout=5.0)
            except Exception as exc:
                self._logger.warning(f"Error stopping event bus: {exc}")

            # 4. Stop and join event loop thread
            self._loop.call_soon_threadsafe(self._loop.stop)
            if self._loop_thread is not None and self._loop_thread.is_alive():
                self._loop_thread.join(timeout=5.0)

            self._loop = None
            self._loop_thread = None

        # 5. Stop HTTP API server
        if self._api_server is not None:
            try:
                self._api_server.stop()
            except Exception as exc:
                self._logger.warning(f"Error stopping API server: {exc}")

        # 6. Unload plugins
        for name in list(self._plugin_loader.loaded_plugins.keys()):
            try:
                self._plugin_loader.unload(name)
            except Exception as exc:
                self._logger.warning(f"Error unloading plugin '{name}': {exc}")

        # 7. Stop storage engine (drains StorageWriter work queue and closes connections)
        try:
            self._storage_engine.stop(timeout_seconds=5.0)
        except Exception as exc:
            self._logger.warning(f"Error stopping storage engine: {exc}")

        self._running = False
        self._logger.info("Cortex application stopped")

    def shutdown(self) -> None:
        """Final cleanup and shutdown."""
        self.stop()
        self._logger.info("Cortex shutdown complete")


def create_app(
    config_path: Path | None = None,
    plugin_dirs: list[Path] | None = None,
    log_file: Path | None = None,
    use_mock_adapter: bool = False,
    clock: Clock | None = None,
    random_generator: RandomGenerator | None = None,
    id_generator: IdGenerator | None = None,
    storage_config: StorageConfig | None = None,
    episode_config: EpisodeConfig | None = None,
) -> CortexApplication:
    """Bootstrap and return a configured CortexApplication instance."""
    # 1. Configuration
    config = AppConfiguration.load(config_path)

    # 2. Logging
    effective_log_file = log_file
    if effective_log_file is None and config.logs_dir:
        effective_log_file = config.logs_dir / "cortex.log"

    log_level = logging.DEBUG if config.debug else logging.INFO
    logger = setup_logging(level=log_level, log_file=effective_log_file, force_reconfigure=True)
    logger.debug(f"Loaded configuration for '{config.name}' (env: {config.environment})")

    # 3. Capability Sandbox
    host_sandbox = CapabilitySandbox(
        module_name="core_host",
        granted=PermissionPolicy.CORE_CAPABILITIES if config.capability_sandboxing else None,
    )

    # 4. System Adapter & Self-Metrics Reader
    self_metrics_reader: SelfMetricsReader
    if use_mock_adapter:
        system_adapter: SystemAdapter = MockSystemAdapter()
        self_metrics_reader = MockSelfMetricsReader()
    else:
        try:
            system_adapter = PsutilSystemAdapter()
            self_metrics_reader = PsutilSelfMetricsReader()
        except Exception as exc:
            logger.warning(f"Failed to initialize PsutilSystemAdapter: {exc}. Falling back to MockSystemAdapter.")
            system_adapter = MockSystemAdapter()
            self_metrics_reader = MockSelfMetricsReader()

    self_identity = self_metrics_reader.get_self_identity()
    recursion_guard = RecursionGuard(self_identity=self_identity)

    # 5. Core Primitives & Event Bus
    effective_clock = clock or SystemClock()
    effective_random = random_generator or SystemRandom()
    effective_id_gen = id_generator or Uuid5IdGenerator()
    probe = CapabilityProbe()
    probe.probe_all()

    event_bus = EventBus(clock=effective_clock)
    event_buffer = EventRingBuffer(max_events=1000)
    detection_buffer = DetectionRingBuffer(max_detections=500)
    metric_series = MetricSeriesBuffer(max_samples_per_key=120, max_keys=100)

    # 6. Event Promotion Pipeline with Recursion Guard
    pipeline = EventPromotionPipeline(
        bus=event_bus,
        id_generator=effective_id_gen,
        series_buffer=metric_series,
        recursion_guard=recursion_guard,
    )

    # 7. Detection Engine & Rules
    event_window = EventWindow(clock=effective_clock, max_events=1000, max_age_seconds=3600.0)
    detectors = (
        RapidProcessSpawnRule(),
        ShortLivedProcessStormRule(),
        MetricSpikeRule(),
        ConnectionSurgeRule(),
        ThresholdFlappingRule(),
        PressureCombinationRule(),
    )
    suppressor = AlertStormSuppressor(cooldown_seconds=60.0)
    detection_engine = DetectionEngine(
        detectors=detectors,
        window=event_window,
        series=metric_series,
        clock=effective_clock,
        id_generator=effective_id_gen,
        suppressor=suppressor,
    )

    # 8. Storage Engine & Repositories
    effective_storage_config = storage_config
    if effective_storage_config is None:
        db_path = config.base_dir / "cortex.db"
        effective_storage_config = StorageConfig(database_path=db_path)

    storage_engine = StorageEngine(
        config=effective_storage_config,
        clock=effective_clock,
        random_gen=effective_random,
    )

    # 9. Episode Engine & Repository
    effective_ep_config = episode_config or EpisodeConfig()
    episode_engine = EpisodeEngine(config=effective_ep_config)
    episode_repository = EpisodeRepository()

    # 10. Persistence Subscriber
    persistence_subscriber = PersistenceSubscriber(
        engine=storage_engine,
        clock=effective_clock,
    )

    # Wire event bus subscriber for ring buffer, detection evaluation, and persistence
    def _on_event(evt: Event[Any]) -> None:
        event_buffer.append(evt)
        persistence_subscriber.handle_event(evt)

        # Correlate into episodes
        now_dt = datetime.fromisoformat(effective_clock.now_utc_iso())
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=UTC)
        changes = episode_engine.ingest(evt)

        for chg in changes:
            u = episode_repository.apply(chg, now_dt)
            storage_engine.submit(u)


        # Evaluate detections
        dets = detection_engine.handle_event(evt)
        for d in dets:
            detection_buffer.append(d)
            persistence_subscriber.handle_detection(d)

    event_bus.subscribe(

        SubscriptionOptions(
            subscriber_id="core_detection_and_buffer",
            lanes=frozenset([EventLane.CRITICAL, EventLane.METRIC]),
            event_types=None,
            queue_maxsize=1000,
            overflow_policy=OverflowPolicy.COALESCE_THEN_DROP_OLDEST,
            max_consecutive_failures=5,
        ),
        _on_event,
    )

    # 11. Self-Monitoring Collector
    selfmon_collector = SelfMonCollector(
        self_identity=self_identity,
        metrics_reader=self_metrics_reader,
        storage_engine=storage_engine,
        clock=effective_clock,
    )

    # 12. Timeline Query Engine
    timeline_engine = TimelineEngine(
        config=effective_storage_config,
        storage_engine=storage_engine,
    )


    # 13. Scheduler with Global Result Sink
    scheduler = ObservationScheduler(
        clock=effective_clock,
        random_gen=effective_random,
        result_sink=pipeline,
    )

    # 14. Observers
    cpu_obs = CpuObserver(probe=probe, clock=effective_clock, reader=system_adapter)
    mem_obs = MemoryObserver(probe=probe, clock=effective_clock, reader=system_adapter)
    proc_obs = ProcessObserver(probe=probe, clock=effective_clock, reader=system_adapter)
    net_obs = NetworkObserver(probe=probe, clock=effective_clock, reader=system_adapter)
    disk_obs = DiskObserver(probe=probe, clock=effective_clock, reader=system_adapter)

    for obs, cap in [
        (cpu_obs, Capability.SYSTEM_CPU_READ),
        (mem_obs, Capability.SYSTEM_MEMORY_READ),
        (proc_obs, Capability.SYSTEM_PROCESS_READ),
        (net_obs, Capability.SYSTEM_NETWORK_READ),
        (disk_obs, Capability.SYSTEM_DISK_READ),
    ]:
        probe_res = probe.get_result(cap)
        if probe_res.should_schedule:
            scheduler.register(
                obs,
                interval_seconds=config.metrics_collection_interval if hasattr(config, "metrics_collection_interval") else 5.0,
            )

    # 15. Dependency Container
    container = get_container()
    container.register_instance(AppConfiguration, config)
    container.register_instance(CapabilitySandbox, host_sandbox)
    container.register_instance(SystemAdapter, system_adapter)
    container.register_instance(CapabilityProbe, probe)
    container.register_instance(Clock, effective_clock)
    container.register_instance(ObservationScheduler, scheduler)
    container.register_instance(EventBus, event_bus)
    container.register_instance(EventRingBuffer, event_buffer)
    container.register_instance(DetectionRingBuffer, detection_buffer)
    container.register_instance(EventPromotionPipeline, pipeline)
    container.register_instance(DetectionEngine, detection_engine)
    container.register_instance(AlertStormSuppressor, suppressor)
    container.register_instance(StorageEngine, storage_engine)
    container.register_instance(EpisodeEngine, episode_engine)
    container.register_instance(EpisodeRepository, episode_repository)
    container.register_instance(PersistenceSubscriber, persistence_subscriber)
    container.register_instance(RecursionGuard, recursion_guard)
    container.register_instance(SelfMonCollector, selfmon_collector)
    container.register_instance(TimelineEngine, timeline_engine)
    container.register_instance(CpuObserver, cpu_obs)
    container.register_instance(MemoryObserver, mem_obs)
    container.register_instance(ProcessObserver, proc_obs)
    container.register_instance(NetworkObserver, net_obs)
    container.register_instance(DiskObserver, disk_obs)
    container.register_instance(logging.Logger, logger)

    # 16. Plugin Loader
    effective_plugin_dirs = plugin_dirs or [config.plugins_dir]
    plugin_loader = PluginLoader(
        plugin_dirs=effective_plugin_dirs,
        host_sandbox=host_sandbox,
        container=container,
    )
    container.register_instance(PluginLoader, plugin_loader)

    # 18. Extension point 1: Loopback HTTP API server (§F.9)
    from cortex_v1.api.server import ApiServer
    api_server = ApiServer(
        config=config.api,
        storage_engine=storage_engine,
        base_dir=config.base_dir,
        logger=logger,
    )

    # 17. Application
    app = CortexApplication(
        config=config,
        container=container,
        sandbox=host_sandbox,
        system_adapter=system_adapter,
        probe=probe,
        clock=effective_clock,
        scheduler=scheduler,
        plugin_loader=plugin_loader,
        logger=logger,
        event_bus=event_bus,
        event_buffer=event_buffer,
        detection_buffer=detection_buffer,
        promotion_pipeline=pipeline,
        detection_engine=detection_engine,
        suppressor=suppressor,
        storage_engine=storage_engine,
        episode_engine=episode_engine,
        episode_repository=episode_repository,
        persistence_subscriber=persistence_subscriber,
        recursion_guard=recursion_guard,
        selfmon_collector=selfmon_collector,
        timeline_engine=timeline_engine,
        api_server=api_server,
    )

    return app