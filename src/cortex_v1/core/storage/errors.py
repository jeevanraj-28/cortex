"""Exception taxonomy for storage and migration errors."""
from __future__ import annotations

__all__ = [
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
]


class StorageError(Exception):
    """Base exception for all storage-related errors."""


class MigrationError(StorageError):
    """Base exception for migration errors."""


class MigrationChecksumError(MigrationError):
    """Raised when an applied migration's checksum does not match the file on disk."""


class SchemaTooNewError(MigrationError):
    """Raised when the database has a migration version newer than the runner knows about."""


class MigrationContiguityError(MigrationError):
    """Raised when migration files are not numbered contiguously from 0001."""


class UnsupportedDatabasePathError(StorageError):
    """Raised when a database path is on a network share or UNC path."""


class AlreadyRunningError(StorageError):
    """Raised when another Cortex daemon holds the database writer lock."""


class StorageBusyError(StorageError):
    """Raised when acquiring a read-only connection times out."""


class StorageThreadViolationError(StorageError):
    """Raised when a SQLite call is made directly from the asyncio event loop thread."""


class StorageDegradedError(StorageError):
    """Raised when an operation cannot be completed because storage is in degraded mode."""
