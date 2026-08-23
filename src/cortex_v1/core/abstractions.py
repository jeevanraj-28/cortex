from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from cortex_v1.core.contracts import (
    ObservationResult,
)

T = TypeVar("T")


class BaseObserver(ABC, Generic[T]):
    """Base class for system observers.

    Observers are read-only, capability-controlled components.
    """

    def __init__(self, name: str) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    @abstractmethod
    def observe(self) -> ObservationResult[T]:
        """Perform an observation cycle."""
        raise NotImplementedError


class BaseLifecycle(ABC):
    """Base lifecycle helper."""

    @abstractmethod
    def initialize(self, container: Any) -> None:
        """Initialize with dependencies."""
        raise NotImplementedError

    @abstractmethod
    def start(self) -> None:
        """Start lifecycle."""
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        """Stop gracefully."""
        raise NotImplementedError

    @abstractmethod
    def shutdown(self) -> None:
        """Clean up resources."""
        raise NotImplementedError