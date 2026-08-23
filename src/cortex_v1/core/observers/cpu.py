from typing import Any

from cortex_v1.core.adapters import CpuReader
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock
from cortex_v1.core.observers.base import BaseObserver
from cortex_v1.core.sandbox import Capability


class CpuObserver(BaseObserver):
    """Observer for system CPU utilisation.

    Uses an injected CpuReader to obtain CPU metrics.
    Handles the first-sample missing baseline (PARTIAL status) automatically
    via the BaseObserver's _derive_status logic, since the adapter returns
    percent=None on the first call.
    """

    def __init__(
        self,
        probe: CapabilityProbe,
        clock: Clock,
        reader: CpuReader,
    ) -> None:
        super().__init__(
            name="cpu",
            version="1.0.0",
            capability=Capability.SYSTEM_CPU_READ,
            probe=probe,
            clock=clock,
        )
        self._reader = reader

    def _measure(self) -> tuple[Any, str | None]:
        return self._reader.get_cpu()
