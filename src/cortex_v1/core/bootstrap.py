"""Cortex bootstrap module.

Initializes configuration, logging, sandboxes, adapters, clock, scheduler, observers,
event bus, promotion pipeline, detectors, and ring buffers.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from cortex_v1.core.adapters import (
    MockSystemAdapter,
    PsutilSystemAdapter,
    SystemAdapter,
)
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock, RandomGenerator, SystemClock, SystemRandom
from cortex_v1.core.configuration import AppConfiguration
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
from cortex_v1.core.events.buffers import DetectionRingBuffer, EventRingBuffer
from cortex_v1.core.events.bus import (
    EventBus,
    OverflowPolicy,
    SubscriptionOptions,
)
from cortex_v1.core.events.envelope import Event, EventLane
from cortex_v1.core.events.ids import IdGenerator, SequentialIdGenerator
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

__all__ = [
    "CortexApplication",
    "create_app",
]


class CortexApplication:
    """Main Cortex application coordinator.

    Coordinates core foundation services: configuration, logging, DI,
    capability sandboxing, system adapters, probe, scheduler, observers,
    event bus, detection engine, and plugins.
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
        self._initialized: bool = False
        self._running: bool = False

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

        self._initialized = True
        self._logger.info("Cortex foundation initialized successfully")

    def start(self) -> None:
        """Start the Cortex runtime."""
        if not self._initialized:
            self.initialize()

        self._running = True
        self._logger.info("Cortex application runtime started")

    def stop(self) -> None:
        """Gracefully stop the Cortex runtime."""
        if not self._running:
            return

        self._logger.info("Stopping Cortex application...")
        for name in list(self._plugin_loader.loaded_plugins.keys()):
            self._plugin_loader.unload(name)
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

    # 4. System Adapter
    if use_mock_adapter:
        system_adapter: SystemAdapter = MockSystemAdapter()
    elif sys.platform == "win32":
        system_adapter = PsutilSystemAdapter()
    else:
        system_adapter = MockSystemAdapter()

    # 5. Core Primitives & Event Bus
    effective_clock = clock or SystemClock()
    effective_random = random_generator or SystemRandom()
    effective_id_gen = id_generator or SequentialIdGenerator()
    probe = CapabilityProbe()
    probe.probe_all()

    event_bus = EventBus(clock=effective_clock)
    event_buffer = EventRingBuffer(max_events=1000)
    detection_buffer = DetectionRingBuffer(max_detections=500)
    metric_series = MetricSeriesBuffer(max_samples_per_key=120, max_keys=100)

    # 6. Event Promotion Pipeline
    pipeline = EventPromotionPipeline(
        bus=event_bus,
        id_generator=effective_id_gen,
        series_buffer=metric_series,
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

    # Wire event bus subscriber for ring buffer and detection evaluation
    def _on_event(evt: Event[Any]) -> None:
        event_buffer.append(evt)
        dets = detection_engine.handle_event(evt)
        for d in dets:
            detection_buffer.append(d)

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

    # 8. Scheduler with Global Result Sink
    scheduler = ObservationScheduler(
        clock=effective_clock,
        random_gen=effective_random,
        result_sink=pipeline,
    )

    # 9. Observers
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

    # 10. Dependency Container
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
    container.register_instance(CpuObserver, cpu_obs)
    container.register_instance(MemoryObserver, mem_obs)
    container.register_instance(ProcessObserver, proc_obs)
    container.register_instance(NetworkObserver, net_obs)
    container.register_instance(DiskObserver, disk_obs)
    container.register_instance(logging.Logger, logger)

    # 11. Plugin Loader
    effective_plugin_dirs = plugin_dirs or [config.plugins_dir]
    plugin_loader = PluginLoader(
        plugin_dirs=effective_plugin_dirs,
        host_sandbox=host_sandbox,
        container=container,
    )
    container.register_instance(PluginLoader, plugin_loader)

    # 12. Application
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
    )

    return app