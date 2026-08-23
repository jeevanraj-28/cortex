"""Cortex Phase 3 — Storage and persistence package."""
from __future__ import annotations

from cortex_v1.core.storage.checkpoint import (
    CheckpointManager,
)
from cortex_v1.core.storage.compaction import (
    CompactionManager,
    CompactionResult,
)
from cortex_v1.core.storage.contracts import (
    MigrationRecord,
    ResolutionReason,
    ResolvedReference,
    RetentionClass,
    StorageState,
)
from cortex_v1.core.storage.engine import (
    StorageEngine,
)
from cortex_v1.core.storage.errors import (
    AlreadyRunningError,
    MigrationChecksumError,
    MigrationContiguityError,
    MigrationError,
    SchemaTooNewError,
    StorageBusyError,
    StorageDegradedError,
    StorageError,
    StorageThreadViolationError,
    UnsupportedDatabasePathError,
)
from cortex_v1.core.storage.migrations import (
    get_migrations_dir,
)
from cortex_v1.core.storage.migrator import (
    MigrationFile,
    Migrator,
)
from cortex_v1.core.storage.persistence_subscriber import (
    DetectionSink,
    PersistenceSubscriber,
)
from cortex_v1.core.storage.readers import (
    ReadOnlyConnectionPool,
)
from cortex_v1.core.storage.repositories import (
    CapabilityRepository,
    DetectionRepository,
    EventRepository,
    HealthRepository,
    ObservationRepository,
)
from cortex_v1.core.storage.retention import (
    RetentionPruner,
)
from cortex_v1.core.storage.rollup import (
    ObservationRollupManager,
)
from cortex_v1.core.storage.timeformat import (
    UTC_TEXT_FORMAT,
    format_utc,
    parse_utc,
)
from cortex_v1.core.storage.writer import (
    Statement,
    StorageWriter,
    SubmitOutcome,
    WriteUnit,
)

__all__ = [
    # time format
    "UTC_TEXT_FORMAT",
    "format_utc",
    "parse_utc",
    # contracts
    "StorageState",
    "RetentionClass",
    "ResolutionReason",
    "ResolvedReference",
    "MigrationRecord",
    # errors
    "StorageError",
    "MigrationError",
    "MigrationChecksumError",
    "SchemaTooNewError",
    "MigrationContiguityError",
    "UnsupportedDatabasePathError",
    "AlreadyRunningError",
    "StorageBusyError",
    "StorageThreadViolationError",
    "StorageDegradedError",
    # migrations & migrator
    "get_migrations_dir",
    "MigrationFile",
    "Migrator",
    # engine, writer, readers, checkpoint
    "Statement",
    "WriteUnit",
    "SubmitOutcome",
    "StorageWriter",
    "ReadOnlyConnectionPool",
    "CheckpointManager",
    "StorageEngine",
    # repositories
    "CapabilityRepository",
    "ObservationRepository",
    "EventRepository",
    "DetectionRepository",
    "HealthRepository",
    # persistence subscriber
    "DetectionSink",
    "PersistenceSubscriber",
    # retention, rollup, compaction
    "RetentionPruner",
    "ObservationRollupManager",
    "CompactionManager",
    "CompactionResult",
]
