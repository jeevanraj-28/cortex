from typing import Any

from cortex_v1.core.adapters import NetworkReader
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock
from cortex_v1.core.observers.base import BaseObserver
from cortex_v1.core.sandbox import Capability


class NetworkObserver(BaseObserver):
    """Observer for network interfaces and connections.

    Uses an injected NetworkReader to query network metrics.
    """

    def __init__(
        self,
        probe: CapabilityProbe,
        clock: Clock,
        reader: NetworkReader,
    ) -> None:
        super().__init__(
            name="network",
            version="1.0.0",
            capability=Capability.SYSTEM_NETWORK_READ,
            probe=probe,
            clock=clock,
        )
        self._reader = reader

    def _measure(self) -> tuple[Any, str | None]:
        return self._reader.get_network()
