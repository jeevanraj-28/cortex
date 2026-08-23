from typing import Any

from cortex_v1.core.adapters import DiskReader
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock
from cortex_v1.core.observers.base import BaseObserver
from cortex_v1.core.sandbox import Capability


class DiskObserver(BaseObserver):
    """Observer for disk volume I/O counters.

    Uses an injected DiskReader to read storage metrics.
    """

    def __init__(
        self,
        probe: CapabilityProbe,
        clock: Clock,
        reader: DiskReader,
    ) -> None:
        super().__init__(
            name="disk",
            version="1.0.0",
            capability=Capability.SYSTEM_DISK_READ,
            probe=probe,
            clock=clock,
        )
        self._reader = reader

    def _measure(self) -> tuple[Any, str | None]:
        return self._reader.get_disk()
