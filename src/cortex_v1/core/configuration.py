from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class StorageConfig:
    """Configuration for SQLite storage engine and persistence."""

    database_path: Path = field(default_factory=lambda: Path.cwd() / "var" / "cortex.db")
    writer_queue_maxsize: int = 2048
    writer_max_batch_units: int = 64
    writer_retry_max_attempts: int = 5
    writer_retry_cap_seconds: float = 2.0
    read_pool_size: int = 4
    read_acquire_timeout_seconds: float = 2.0
    checkpoint_threshold_bytes: int = 8 * 1024 * 1024
    min_checkpoint_interval_seconds: float = 30.0
    spill_buffer_max_units: int = 4096
    max_page_size: int = 500


@dataclass(frozen=True, slots=True)
class RetentionConfig:
    """Configuration for data retention, compaction, and floors."""

    observation_payload_retention_seconds: float = 3_600.0
    observation_retention_seconds: float = 86_400.0
    event_retention_seconds: float = 604_800.0
    detection_retention_seconds: float = 2_592_000.0
    episode_retention_seconds: float = 2_592_000.0
    health_retention_seconds: float = 604_800.0
    retention_floor_rows: int = 1_000
    max_deletes_per_pass: int = 5_000

    def __post_init__(self) -> None:
        if not (
            self.observation_payload_retention_seconds
            <= self.observation_retention_seconds
            <= self.event_retention_seconds
            <= self.detection_retention_seconds
            <= self.episode_retention_seconds
        ):
            raise ValueError(
                "Retention cutoffs are inconsistent: must satisfy "
                "observation_payload_retention <= observation_retention <= event_retention <= "
                "detection_retention <= episode_retention"
            )


@dataclass(frozen=True, slots=True)
class EpisodeConfig:
    """Configuration for the in-memory episode grouping engine.

    All duration fields are in seconds. Defaults follow §F.11.
    """

    max_gap_seconds: float = 120.0
    """Silence gap after which a QUIESCENCE close fires.
    Unit: seconds. Range: (0.0, ∞).
    """

    max_duration_seconds: float = 1800.0
    """Maximum episode wall time before a MAX_DURATION split fires, opening a successor.
    Unit: seconds. Range: (0.0, ∞).
    """

    terminal_grace_seconds: float = 5.0
    """Grace window after an ACTOR_TERMINAL event before the episode closes.
    Trailing events within this window land in the correct episode, not a new one.
    Unit: seconds. Range: [0.0, ∞).
    """

    max_open_episodes: int = 512
    """Hard cap on the number of simultaneously open episodes.
    When at capacity, the oldest-by-last_activity episode is CAPACITY-closed.
    Unit: count. Range: [1, ∞).
    """

    max_event_ids_per_episode: int = 500
    """Maximum number of event IDs stored per episode (tail-trimmed; event_count remains exact).
    Unit: count. Range: [1, ∞).
    """

    max_merge_depth: int = 4
    """Maximum number of transitive merges per ingest call.
    When exceeded, merge_depth_exceeded is incremented and further merges stop.
    Unit: count. Range: [0, ∞).
    """

    def __post_init__(self) -> None:
        if self.max_gap_seconds <= 0:
            raise ValueError("max_gap_seconds must be > 0")
        if self.max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be > 0")
        if self.terminal_grace_seconds < 0:
            raise ValueError("terminal_grace_seconds must be >= 0")
        if self.max_open_episodes < 1:
            raise ValueError("max_open_episodes must be >= 1")
        if self.max_event_ids_per_episode < 1:
            raise ValueError("max_event_ids_per_episode must be >= 1")
        if self.max_merge_depth < 0:
            raise ValueError("max_merge_depth must be >= 0")


@dataclass(frozen=True, slots=True)
class ApiConfig:
    """Configuration for local loopback HTTP API server."""

    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8787
    allow_non_loopback: bool = False
    token_path: str = "var/api_token"
    max_workers: int = 4
    read_wait_ms: int = 250
    max_range_seconds: int = 86400
    max_limit: int = 500
    request_timeout_seconds: int = 10
    shutdown_timeout_seconds: int = 5


@dataclass(frozen=True, slots=True)
class TuiConfig:
    """Configuration for Textual Terminal User Interface."""

    url: str = "http://127.0.0.1:8787"
    client_timeout_seconds: int = 3
    stale_after_seconds: int = 15
    event_ring_size: int = 500
    min_cols: int = 100
    min_rows: int = 30


@dataclass(frozen=True, slots=True)
class ExplanationConfig:
    """Configuration for deterministic explanation engine."""

    max_range_seconds: int = 3600
    context_padding_seconds: int = 60
    max_events: int = 500
    max_correlations: int = 10
    min_correlation_score: int = 4
    recurrence_lookback_seconds: int = 604800


@dataclass(frozen=True, slots=True)
class ExportConfig:
    """Configuration for evidence export bundles."""

    max_range_seconds: int = 86400
    redact_command_lines: bool = True


@dataclass(frozen=True, slots=True)
class ReasoningConfig:
    """Configuration for reasoning worker and provider (§F.13.1)."""

    enabled: bool = True
    provider: str = "null"
    max_items: int = 40
    max_package_chars: int = 24000
    max_field_chars: int = 240
    timeout_seconds: int = 30
    queue_maxsize: int = 4
    max_attempts: int = 2


@dataclass(frozen=True, slots=True)
class ModelConfig:
    """Configuration for external model server (§F.13.2)."""

    endpoint: str = "http://127.0.0.1:11434"
    name: str = ""
    digest: str = ""
    seed: int = 7
    num_predict: int = 1024
    max_response_bytes: int = 262144


@dataclass(frozen=True, slots=True)
class RecommendationsConfig:
    """Configuration for closed recommendation catalogue and generator (§F.13.3)."""

    enabled: bool = True
    max_results: int = 5
    default_staleness_seconds: int = 3600


@dataclass(frozen=True, slots=True)
class ActionsConfig:
    """Configuration for controlled actions boundary (§F.13.4)."""

    enabled: bool = False
    permitted_risk_tiers: tuple[str, ...] = ("investigate", "safe_diagnostic")
    approval_ttl_seconds: int = 300
    cooldown_seconds: int = 600
    rate_limit_per_hour: int = 6
    allow_api_approval: bool = False
    output_dir: str = "var/action_output"
    actor_allowlist: tuple[str, ...] = ("local_operator",)
    allow_non_loopback_model: bool = False


@dataclass
class AppConfiguration:
    """Production configuration system for Cortex v1.0."""

    name: str = "cortex-v1"

    version: str = "1.0.0"
    environment: str = "production"
    debug: bool = False

    # Paths
    base_dir: Path = field(default_factory=lambda: Path.cwd())
    config_dir: Path = field(default_factory=lambda: Path.cwd() / "config")
    data_dir: Path = field(default_factory=lambda: Path.cwd() / "data")
    logs_dir: Path = field(default_factory=lambda: Path.cwd() / "logs")
    plugins_dir: Path = field(default_factory=lambda: Path.cwd() / "plugins")

    # Feature flags
    enable_timeline: bool = True
    enable_episode_manager: bool = True
    enable_plugin_loading: bool = True
    capability_sandboxing: bool = True

    # Observation settings
    default_sampling_interval: float = 1.0
    max_episode_duration: int = 3600  # seconds

    # Storage and retention settings
    storage: StorageConfig = field(default_factory=StorageConfig)
    retention: RetentionConfig = field(default_factory=RetentionConfig)

    # Presentation, api, tui, explanation, export settings
    api: ApiConfig = field(default_factory=ApiConfig)
    tui: TuiConfig = field(default_factory=TuiConfig)
    explanation: ExplanationConfig = field(default_factory=ExplanationConfig)
    export: ExportConfig = field(default_factory=ExportConfig)

    # Phase 5 reasoning, model, recommendations, actions settings
    reasoning: ReasoningConfig = field(default_factory=ReasoningConfig)
    model: ModelConfig = field(default_factory=ModelConfig)
    recommendations: RecommendationsConfig = field(default_factory=RecommendationsConfig)
    actions: ActionsConfig = field(default_factory=ActionsConfig)


    def validate(self) -> None:
        """Validate configuration values."""
        if self.default_sampling_interval <= 0:
            raise ValueError(f"default_sampling_interval must be positive, got {self.default_sampling_interval}")
        if self.max_episode_duration <= 0:
            raise ValueError(f"max_episode_duration must be positive, got {self.max_episode_duration}")

    def ensure_directories(self) -> None:
        """Ensure runtime directories exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load(cls, path: Path | None = None) -> AppConfiguration:
        """Load configuration from TOML file with environment variable overrides."""
        config_data: dict[str, Any] = {}

        # Search paths if not explicitly provided
        candidate_paths = [path] if path else [
            Path.cwd() / "config" / "config.toml",
            Path.cwd() / "config.toml",
        ]

        for p in candidate_paths:
            if p and p.exists() and p.is_file():
                try:
                    import tomllib
                    with open(p, "rb") as f:
                        config_data = tomllib.load(f)
                    break
                except Exception as e:
                    raise RuntimeError(f"Failed to parse configuration file '{p}': {e}") from e

        # Resolve path strings to Path objects
        base_dir = Path(config_data.get("base_dir", Path.cwd()))
        config_dir = Path(config_data.get("config_dir", base_dir / "config"))
        data_dir = Path(config_data.get("data_dir", base_dir / "data"))
        logs_dir = Path(config_data.get("logs_dir", base_dir / "logs"))
        plugins_dir = Path(config_data.get("plugins_dir", base_dir / "plugins"))

        # Environment variable overrides
        debug_env = os.environ.get("CORTEX_DEBUG")
        debug_val = config_data.get("debug", False)
        if debug_env is not None:
            debug_val = debug_env.strip().lower() in ("1", "true", "yes", "on")

        env_val = os.environ.get("CORTEX_ENVIRONMENT", config_data.get("environment", "production"))
        if "CORTEX_DATA_DIR" in os.environ:
            data_dir = Path(os.environ["CORTEX_DATA_DIR"])
        if "CORTEX_LOGS_DIR" in os.environ:
            logs_dir = Path(os.environ["CORTEX_LOGS_DIR"])

        # Parse nested config sections
        storage_cfg = StorageConfig(**config_data.get("storage", {})) if "storage" in config_data else StorageConfig()
        retention_cfg = RetentionConfig(**config_data.get("retention", {})) if "retention" in config_data else RetentionConfig()
        api_cfg = ApiConfig(**config_data.get("api", {})) if "api" in config_data else ApiConfig()
        tui_cfg = TuiConfig(**config_data.get("tui", {})) if "tui" in config_data else TuiConfig()
        explanation_cfg = ExplanationConfig(**config_data.get("explanation", {})) if "explanation" in config_data else ExplanationConfig()
        export_cfg = ExportConfig(**config_data.get("export", {})) if "export" in config_data else ExportConfig()
        reasoning_cfg = ReasoningConfig(**config_data.get("reasoning", {})) if "reasoning" in config_data else ReasoningConfig()
        model_cfg = ModelConfig(**config_data.get("model", {})) if "model" in config_data else ModelConfig()
        recommendations_cfg = RecommendationsConfig(**config_data.get("recommendations", {})) if "recommendations" in config_data else RecommendationsConfig()
        actions_cfg = ActionsConfig(**config_data.get("actions", {})) if "actions" in config_data else ActionsConfig()

        config = cls(
            name=config_data.get("name", "cortex-v1"),
            version=config_data.get("version", "1.0.0"),
            environment=env_val,
            debug=debug_val,
            base_dir=base_dir,
            config_dir=config_dir,
            data_dir=data_dir,
            logs_dir=logs_dir,
            plugins_dir=plugins_dir,
            enable_timeline=config_data.get("enable_timeline", True),
            enable_episode_manager=config_data.get("enable_episode_manager", True),
            enable_plugin_loading=config_data.get("enable_plugin_loading", True),
            capability_sandboxing=config_data.get("capability_sandboxing", True),
            default_sampling_interval=float(config_data.get("default_sampling_interval", 1.0)),
            max_episode_duration=int(config_data.get("max_episode_duration", 3600)),
            storage=storage_cfg,
            retention=retention_cfg,
            api=api_cfg,
            tui=tui_cfg,
            explanation=explanation_cfg,
            export=export_cfg,
            reasoning=reasoning_cfg,
            model=model_cfg,
            recommendations=recommendations_cfg,
            actions=actions_cfg,
        )

        config.validate()
        return config

    def to_dict(self) -> dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            "name": self.name,
            "version": self.version,
            "environment": self.environment,
            "debug": self.debug,
            "base_dir": str(self.base_dir),
            "config_dir": str(self.config_dir),
            "data_dir": str(self.data_dir),
            "logs_dir": str(self.logs_dir),
            "plugins_dir": str(self.plugins_dir),
            "enable_timeline": self.enable_timeline,
            "enable_episode_manager": self.enable_episode_manager,
            "enable_plugin_loading": self.enable_plugin_loading,
            "capability_sandboxing": self.capability_sandboxing,
            "default_sampling_interval": self.default_sampling_interval,
            "max_episode_duration": self.max_episode_duration,
            "api": {
                "enabled": self.api.enabled,
                "host": self.api.host,
                "port": self.api.port,
                "allow_non_loopback": self.api.allow_non_loopback,
                "token_path": self.api.token_path,
                "max_workers": self.api.max_workers,
                "read_wait_ms": self.api.read_wait_ms,
                "max_range_seconds": self.api.max_range_seconds,
                "max_limit": self.api.max_limit,
                "request_timeout_seconds": self.api.request_timeout_seconds,
                "shutdown_timeout_seconds": self.api.shutdown_timeout_seconds,
            },
            "reasoning": {
                "enabled": self.reasoning.enabled,
                "provider": self.reasoning.provider,
                "max_items": self.reasoning.max_items,
                "max_package_chars": self.reasoning.max_package_chars,
                "max_field_chars": self.reasoning.max_field_chars,
                "timeout_seconds": self.reasoning.timeout_seconds,
                "queue_maxsize": self.reasoning.queue_maxsize,
                "max_attempts": self.reasoning.max_attempts,
            },
            "model": {
                "endpoint": self.model.endpoint,
                "name": self.model.name,
                "digest": self.model.digest,
                "seed": self.model.seed,
                "num_predict": self.model.num_predict,
                "max_response_bytes": self.model.max_response_bytes,
            },
            "recommendations": {
                "enabled": self.recommendations.enabled,
                "max_results": self.recommendations.max_results,
                "default_staleness_seconds": self.recommendations.default_staleness_seconds,
            },
            "actions": {
                "enabled": self.actions.enabled,
                "permitted_risk_tiers": list(self.actions.permitted_risk_tiers),
                "approval_ttl_seconds": self.actions.approval_ttl_seconds,
                "cooldown_seconds": self.actions.cooldown_seconds,
                "rate_limit_per_hour": self.actions.rate_limit_per_hour,
                "allow_api_approval": self.actions.allow_api_approval,
                "output_dir": self.actions.output_dir,
                "actor_allowlist": list(self.actions.actor_allowlist),
                "allow_non_loopback_model": self.actions.allow_non_loopback_model,
            },
        }


    def save(self, path: Path | None = None) -> None:
        """Save configuration to TOML file."""
        if path is None:
            path = self.config_dir / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)

        try:
            import tomli_w
            with open(path, "wb") as f:
                tomli_w.dump(self.to_dict(), f)
        except ImportError:
            # Fallback simple TOML writer for basic types if tomli_w is not present
            with open(path, "w", encoding="utf-8") as f:
                for k, v in self.to_dict().items():
                    if isinstance(v, bool):
                        f.write(f"{k} = {str(v).lower()}\n")
                    elif isinstance(v, (int, float)):
                        f.write(f"{k} = {v}\n")
                    else:
                        f.write(f'{k} = "{v}"\n')


def get_config() -> AppConfiguration:
    """Global configuration accessor."""
    return AppConfiguration.load()