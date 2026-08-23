from typing import Any

from cortex_v1.core.adapters import ProcessReader
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock
from cortex_v1.core.observers.base import BaseObserver
from cortex_v1.core.sandbox import Capability


class ProcessObserver(BaseObserver):
    """Observer for system process table inspection.

    Uses an injected ProcessReader to inspect running processes.
    """

    def __init__(
        self,
        probe: CapabilityProbe,
        clock: Clock,
        reader: ProcessReader,
        include_command_line: bool = False,
    ) -> None:
        super().__init__(
            name="process",
            version="1.0.0",
            capability=Capability.SYSTEM_PROCESS_READ,
            probe=probe,
            clock=clock,
        )
        self._reader = reader
        self._include_command_line = include_command_line

    def _measure(self) -> tuple[Any, str | None]:
        return self._reader.get_processes(include_command_line=self._include_command_line)
