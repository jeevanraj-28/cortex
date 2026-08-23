import asyncio
import dataclasses
import logging
import uuid
from abc import ABC, abstractmethod
from typing import Any

from cortex_v1.core.adapters.errors import (
    CapabilityUnavailableError,
    MeasurementFailedError,
    MeasurementTimeoutError,
)
from cortex_v1.core.capability_probe import CapabilityProbe
from cortex_v1.core.clock import Clock
from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)
from cortex_v1.core.sandbox import Capability

logger = logging.getLogger(__name__)

def _derive_status(snapshot: Any, reason: str | None) -> ObservationStatus:
    """Determine ObservationStatus based on reason string from the adapter.

    Design contract (per ADR-011 and P1.5 review):
      - The adapter drives None fields and communicates WHY via the reason string.
      - If the adapter returns reason=None, all fields the observer cares about
        are populated → SUCCESS.
      - If the adapter returns a non-None reason, at least one rate/delta field
        is None because of a known backend condition (no_prior_sample, counter_reset,
        etc.) → PARTIAL.

    This avoids the fragile field-scan approach that would fire on fields that are
    intentionally absent (e.g. per_core_percent=None when per-core collection is
    disabled).
    """
    return ObservationStatus.PARTIAL if reason is not None else ObservationStatus.SUCCESS


class BaseObserver(ABC):
    """Abstract base class for all Cortex observers.

    Implements the SchedulableObserver protocol.
    Provides standard capabilities:
    - Sequence accounting (incremented exactly once per cycle on the instance).
    - Clock tracking (duration measurement).
    - Capability gating (fast-fails on UNAVAILABLE/UNSUPPORTED using cached probe results).
    - Exception translation (adapter errors to ObservationResult failures).
    - Blocking call isolation (wraps adapter reads in asyncio.to_thread).

    A thread cannot be cancelled cleanly. If the per-attempt timeout fires,
    asyncio.to_thread is abandoned, we emit TIMED_OUT (via propagation of CancelledError 
    back to the scheduler's timeout wrapper), and the thread's eventual result is discarded.
    """

    def __init__(
        self,
        name: str,
        version: str,
        capability: Capability,
        probe: CapabilityProbe,
        clock: Clock,
    ):
        self._name = name
        self._version = version
        self._capability = capability
        self._probe = probe
        self._clock = clock
        self._sequence = 0
        self._mechanism = "unknown"

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    @property
    def clock(self) -> Clock:
        return self._clock

    async def observe_async(self) -> ObservationResult[Any]:
        """Execute one observation cycle, yielding exactly one ObservationResult.

        Unhandled exceptions are translated into FAILED results.
        Sequence is unconditionally incremented at the start of the method.
        """
        self._sequence += 1
        seq = self._sequence
        start_ts = self._clock.monotonic()

        try:
            # 1. Capability Gating (read cached result, no cycle-probing)
            cap_result = self._probe.cached_results.get(self._capability)
            if cap_result is None:
                cap_result = self._probe.get_result(self._capability)
                
            self._mechanism = cap_result.mechanism or "unknown"
            cap_status = cap_result.status

            if cap_status == CapabilityStatus.UNSUPPORTED:
                logger.error(f"Scheduling bug: observer '{self._name}' ran but capability is UNSUPPORTED.")
                return self._build_result(
                    sequence=seq,
                    duration_ms=self._clock.monotonic() - start_ts,
                    status=ObservationStatus.FAILED,
                    data=None,
                    cap_status=cap_status,
                    error_code="scheduled_unsupported_capability",
                    error_detail=cap_result.reason,
                    quality=ObservationQuality(completeness=0.0)
                )

            if cap_status in {CapabilityStatus.UNAVAILABLE, CapabilityStatus.FAILED}:
                return self._build_result(
                    sequence=seq,
                    duration_ms=self._clock.monotonic() - start_ts,
                    status=ObservationStatus.UNAVAILABLE,
                    data=None,
                    cap_status=cap_status,
                    quality=ObservationQuality(completeness=0.0, notes=cap_result.reason)
                )

            # 2. Synchronous Adapter execution wrapped in to_thread
            snapshot, reason = await asyncio.to_thread(self._measure)

            # 3. Status Derivation and Quality Construction
            status = _derive_status(snapshot, reason)

            if status == ObservationStatus.SUCCESS:
                quality = ObservationQuality(
                    completeness=1.0,
                    missing_fields=(),
                    notes=None,
                )
            else:
                missing_fields = []
                if dataclasses.is_dataclass(snapshot):
                    for f in dataclasses.fields(snapshot):
                        if getattr(snapshot, f.name) is None:
                            missing_fields.append(f.name)
                quality = ObservationQuality(
                    completeness=0.5,
                    missing_fields=tuple(missing_fields),
                    notes=reason or "partial_data",
                )

            return self._build_result(
                sequence=seq,
                duration_ms=self._clock.monotonic() - start_ts,
                status=status,
                data=snapshot,
                cap_status=cap_status,
                quality=quality
            )

        except CapabilityUnavailableError as e:
            return self._build_result(
                sequence=seq,
                duration_ms=self._clock.monotonic() - start_ts,
                status=ObservationStatus.UNAVAILABLE,
                data=None,
                cap_status=CapabilityStatus.UNAVAILABLE,
                quality=ObservationQuality(completeness=0.0, notes=e.error_code)
            )
        except MeasurementFailedError as e:
            return self._build_result(
                sequence=seq,
                duration_ms=self._clock.monotonic() - start_ts,
                status=ObservationStatus.FAILED,
                data=None,
                cap_status=CapabilityStatus.SUPPORTED,
                error_code=e.error_code,
                error_detail=str(e),
                quality=ObservationQuality(completeness=0.0)
            )
        except MeasurementTimeoutError as e:
            return self._build_result(
                sequence=seq,
                duration_ms=self._clock.monotonic() - start_ts,
                status=ObservationStatus.TIMED_OUT,
                data=None,
                cap_status=CapabilityStatus.SUPPORTED,
                error_code=e.error_code,
                error_detail=str(e),
                quality=ObservationQuality(completeness=0.0)
            )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            return self._build_result(
                sequence=seq,
                duration_ms=self._clock.monotonic() - start_ts,
                status=ObservationStatus.FAILED,
                data=None,
                cap_status=CapabilityStatus.SUPPORTED,
                error_code="unexpected_error",
                error_detail=f"{type(e).__name__}: {e!s}",
                quality=ObservationQuality(completeness=0.0)
            )

    @abstractmethod
    def _measure(self) -> tuple[Any, str | None]:
        """Implemented by subclasses to execute synchronous adapter reading.

        This runs in a worker thread. It must return a tuple of (snapshot, reason).
        reason is an optional string explaining any None fields (e.g., 'no_prior_sample').
        It may raise AdapterError subclasses.
        """

    def _build_result(
        self,
        sequence: int,
        duration_ms: float,
        status: ObservationStatus,
        data: Any,
        cap_status: CapabilityStatus,
        quality: ObservationQuality,
        error_code: str | None = None,
        error_detail: str | None = None,
    ) -> ObservationResult[Any]:
        return ObservationResult(
            observation_id=uuid.uuid4().hex,
            observer_id=self._name,
            observer_version=self._version,
            sequence=sequence,
            observed_at_utc=self._clock.now_utc_iso(),
            monotonic_ts=self._clock.monotonic(),
            duration_ms=max(0.0, duration_ms * 1000.0),
            status=status,
            data=data,
            quality=quality,
            capability_status=cap_status,
            mechanism=self._mechanism,
            error_code=error_code,
            error_detail=error_detail,
        )

    def make_fallback_result(
        self,
        status: ObservationStatus,
        error_code: str,
        error_detail: str | None = None,
        duration_ms: float = 0.0,
    ) -> ObservationResult[Any]:
        """Provides a fallback result when the scheduler fails to run observe_async.
        
        This satisfies the SchedulableObserver protocol.
        """
        self._sequence += 1
        return self._build_result(
            sequence=self._sequence,
            duration_ms=duration_ms / 1000.0,  # _build_result multiplies by 1000, so we divide here
            status=status,
            data=None,
            cap_status=CapabilityStatus.SUPPORTED, # We don't know, assume supported
            quality=ObservationQuality(completeness=0.0),
            error_code=error_code,
            error_detail=error_detail,
        )
