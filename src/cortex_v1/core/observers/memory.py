from typing import Any

from cortex_v1.core.adapters import MemoryReader
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock
from cortex_v1.core.observers.base import BaseObserver
from cortex_v1.core.sandbox import Capability


class MemoryObserver(BaseObserver):
    """Observer for system memory utilisation.

    Uses an injected MemoryReader to obtain memory metrics.
    """

    def __init__(
        self,
        probe: CapabilityProbe,
        clock: Clock,
        reader: MemoryReader,
    ) -> None:
        super().__init__(
            name="memory",
            version="1.0.0",
            capability=Capability.SYSTEM_MEMORY_READ,
            probe=probe,
            clock=clock,
        )
        self._reader = reader

    def _measure(self) -> tuple[Any, str | None]:
        return self._reader.get_memory()
