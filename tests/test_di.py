import pytest

from cortex_v1.core.di import (
    CircularDependencyError,
    DependencyContainer,
    DependencyResolutionError,
    get_container,
    inject,
    reset_container,
)


class ServiceA:
    def __init__(self, name: str = "A") -> None:
        self.name = name


class ServiceB:
    def __init__(self, a: ServiceA) -> None:
        self.a = a


class CircularX:
    def __init__(self, y: "CircularY") -> None:
        self.y = y


class CircularY:
    def __init__(self, x: CircularX) -> None:
        self.x = x


def test_register_instance():
    c = DependencyContainer()
    instance = ServiceA("singleton_instance")
    c.register_instance(ServiceA, instance)

    assert c.has(ServiceA)
    resolved = c.resolve(ServiceA)
    assert resolved is instance
    assert resolved.name == "singleton_instance"


def test_register_factory_singleton():
    c = DependencyContainer()
    count = 0

    def factory():
        nonlocal count
        count += 1
        return ServiceA(f"inst_{count}")

    c.register_factory(ServiceA, factory, singleton=True)

    r1 = c.resolve(ServiceA)
    r2 = c.resolve(ServiceA)
    assert r1 is r2
    assert count == 1


def test_register_factory_transient():
    c = DependencyContainer()
    count = 0

    def factory():
        nonlocal count
        count += 1
        return ServiceA(f"inst_{count}")

    c.register_factory(ServiceA, factory, singleton=False)

    r1 = c.resolve(ServiceA)
    r2 = c.resolve(ServiceA)
    assert r1 is not r2
    assert r1.name == "inst_1"
    assert r2.name == "inst_2"
    assert count == 2


def test_composite_dependency_resolution():
    c = DependencyContainer()
    c.register_instance(ServiceA, ServiceA("root_a"))
    c.register_factory(ServiceB, lambda container: ServiceB(container.resolve(ServiceA)))

    b = c.resolve(ServiceB)
    assert isinstance(b, ServiceB)
    assert b.a.name == "root_a"


def test_missing_dependency_raises_error():
    c = DependencyContainer()
    with pytest.raises(DependencyResolutionError, match="No registration found"):
        c.resolve(ServiceA)


def test_circular_dependency_detection():
    c = DependencyContainer()
    c.register_factory(CircularX, lambda container: CircularX(container.resolve(CircularY)))
    c.register_factory(CircularY, lambda container: CircularY(container.resolve(CircularX)))

    with pytest.raises(CircularDependencyError, match="Circular dependency detected"):
        c.resolve(CircularX)


def test_global_container_and_inject():
    reset_container()
    c = get_container()
    c.register_instance(ServiceA, ServiceA("global_a"))

    injected = inject(ServiceA)
    assert injected.name == "global_a"
