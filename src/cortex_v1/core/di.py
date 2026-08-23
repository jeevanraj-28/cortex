"""Explicit, predictable Dependency Injection container for Cortex v1.

Design Philosophy:
------------------
Replaces reflection-based auto-wiring with an explicit, observable service container.
- Explicit registrations: instances, factories, and types.
- Predictable lifecycles: explicitly scoped singletons or transients.
- Zero string-annotation reflection bugs.
- Circular dependency detection with clear diagnostics.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any, TypeVar, Union, cast

T = TypeVar("T")
ServiceKey = Union[type[T], str]


class DependencyResolutionError(Exception):
    """Raised when a dependency cannot be resolved."""


class CircularDependencyError(DependencyResolutionError):
    """Raised when a circular dependency cycle is detected."""


class DependencyContainer:
    """Explicit, lightweight dependency injection container."""

    def __init__(self) -> None:
        self._instances: dict[Any, Any] = {}
        self._factories: dict[Any, Callable[..., Any]] = {}
        self._is_singleton: dict[Any, bool] = {}
        self._resolution_stack: set[Any] = set()

    def register_instance(self, service_key: ServiceKey[T], instance: T) -> None:
        """Register a pre-constructed singleton instance."""
        self._instances[service_key] = instance
        self._is_singleton[service_key] = True

    def register_factory(
        self,
        service_key: ServiceKey[T],
        factory: Callable[..., T],
        singleton: bool = False,
    ) -> None:
        """Register a factory callable.

        The factory may take 0 arguments or take the `container` as its first parameter.
        """
        self._factories[service_key] = factory
        self._is_singleton[service_key] = singleton
        if service_key in self._instances:
            del self._instances[service_key]

    def register_type(
        self,
        service_key: ServiceKey[T],
        impl_cls: type[T],
        singleton: bool = False,
    ) -> None:
        """Register a class to be instantiated with 0-arg constructor or factory."""
        self.register_factory(service_key, lambda c: impl_cls(), singleton=singleton)

    def has(self, service_key: ServiceKey[Any]) -> bool:
        """Check if a service is registered."""
        return service_key in self._instances or service_key in self._factories

    def resolve(self, service_key: ServiceKey[T]) -> T:
        """Resolve a service by its type or key."""
        # 1. Check existing instance
        if service_key in self._instances:
            return cast(T, self._instances[service_key])

        # 2. Check factory
        if service_key not in self._factories:
            key_name = getattr(service_key, "__name__", str(service_key))
            raise DependencyResolutionError(
                f"No registration found for service '{key_name}' in DependencyContainer."
            )

        # 3. Cycle detection
        if service_key in self._resolution_stack:
            chain = " -> ".join(
                getattr(k, "__name__", str(k)) for k in self._resolution_stack
            ) + f" -> {getattr(service_key, '__name__', str(service_key))}"
            raise CircularDependencyError(f"Circular dependency detected: {chain}")

        self._resolution_stack.add(service_key)
        try:
            factory = self._factories[service_key]
            # Check whether factory accepts container argument
            try:
                sig = inspect.signature(factory)
                if len(sig.parameters) > 0:
                    instance = factory(self)
                else:
                    instance = factory()
            except (ValueError, TypeError):
                instance = factory(self)

            # Store if singleton
            if self._is_singleton.get(service_key, False):
                self._instances[service_key] = instance

            return cast(T, instance)
        finally:
            self._resolution_stack.remove(service_key)

    def clear(self) -> None:
        """Reset the container."""
        self._instances.clear()
        self._factories.clear()
        self._is_singleton.clear()
        self._resolution_stack.clear()


# Global default container
_global_container: DependencyContainer | None = None


def get_container() -> DependencyContainer:
    """Get the global container instance."""
    global _global_container
    if _global_container is None:
        _global_container = DependencyContainer()
    return _global_container


def reset_container() -> None:
    """Reset the global container instance."""
    global _global_container
    _global_container = DependencyContainer()


def inject(service_key: ServiceKey[T]) -> T:
    """Resolve a service from the global container."""
    return get_container().resolve(service_key)