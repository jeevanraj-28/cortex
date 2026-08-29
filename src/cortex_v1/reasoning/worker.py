"""Single-flight reasoning worker thread and queue management (§F.10, §F.11).

TRUST: Reasoning runs on an isolated background thread with a bounded queue.
No I/O or model latency touches the event loop or collection pipeline.
"""
from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import Any

from cortex_v1.core.clock import Clock
from cortex_v1.core.configuration import ReasoningConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.selfmon.recursion_guard import RecursionGuard
from cortex_v1.core.storage.repositories.reasoning_repository import ReasoningRepository
from cortex_v1.core.storage.writer import StorageWriter
from cortex_v1.reasoning.claims import GroundedResponse, validate_claims
from cortex_v1.reasoning.contracts import (
    EvidenceState,
    ModelStatus,
    ReasoningIntegrity,
    ReasoningProvider,
    ReasoningRequest,
)
from cortex_v1.reasoning.parser import (
    ParseRejection,
    parse_response,
    render_retry_feedback,
)
from cortex_v1.reasoning.prompt import render_prompt
from cortex_v1.reasoning.schema import RESPONSE_JSON_SCHEMA

__all__ = ["ReasoningWorker", "SubmitResult"]



def _empty_integrity(retry_used: bool = False) -> ReasoningIntegrity:
    return ReasoningIntegrity(
        dropped_unknown_evidence_id=0,
        dropped_no_surviving_reference=0,
        dropped_language_violation=0,
        downgraded_no_reference=0,
        downgraded_causal_unsupported=0,
        downgraded_by_policy=0,
        truncated_strings=0,
        retry_used=retry_used,
        cap_ids=(),
    )


@dataclass(frozen=True, slots=True)

class SubmitResult:
    """Outcome of submitting a reasoning request to the worker queue."""

    accepted: bool
    request_id: str | None = None
    reason: str | None = None


class ReasoningWorker:
    """Bounded, single-flight reasoning worker thread with persistence and retry support."""

    def __init__(
        self,
        config: ReasoningConfig,
        provider: ReasoningProvider,
        repository: ReasoningRepository,
        writer: StorageWriter,
        clock: Clock,
        id_generator: Any | None = None,
        recursion_guard: RecursionGuard | None = None,
    ) -> None:
        self._config = config
        self._provider = provider
        self._repository = repository
        self._writer = writer
        self._clock = clock
        self._id_gen = id_generator or SequentialIdGenerator()
        self._recursion_guard = recursion_guard

        self._queue: queue.Queue[ReasoningRequest | None] = queue.Queue(maxsize=config.queue_maxsize)
        self._running = False
        self._thread: threading.Thread | None = None
        self._dropped_queue_full_count = 0
        self._in_flight_lock = threading.Lock()
        self._in_flight_request_id: str | None = None
        self._tls = threading.local()

    @property
    def dropped_queue_full_count(self) -> int:
        return self._dropped_queue_full_count

    @property
    def in_flight_request_id(self) -> str | None:
        with self._in_flight_lock:
            return self._in_flight_request_id

    def start(self) -> None:
        """Start background worker thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._worker_loop,
            name="cortex-reasoning-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Gracefully stop worker thread and cancel unstarted queued items."""
        self._running = False
        try:
            self._queue.put_nowait(None)  # Sentinel to wake up thread
        except queue.Full:
            pass

        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)

        # Cancel remaining unprocessed queued items in DB
        while not self._queue.empty():
            try:
                item = self._queue.get_nowait()
                if item is not None:
                    unit = self._repository.update_request_status(
                        item.request_id,
                        status="CANCELLED",
                        error_detail="Reasoning worker stopped before execution.",
                        now_utc=self._clock.now_utc(),
                    )
                    self._writer.submit(unit)
            except queue.Empty:
                break

    def submit(self, request: ReasoningRequest) -> SubmitResult:
        """Submit a reasoning request to the bounded queue."""
        if getattr(self._tls, "executing_reasoning", False):
            raise RuntimeError(
                "Recursion detected: reasoning submit() was invoked from inside reasoning execution."
            )

        now = self._clock.now_utc()
        try:
            self._queue.put_nowait(request)
            unit = self._repository.store_request(
                request,
                status="PENDING",
                now_utc=now,
            )
            self._writer.submit(unit)
            return SubmitResult(accepted=True, request_id=request.request_id)
        except queue.Full:
            self._dropped_queue_full_count += 1
            unit = self._repository.store_request(
                request,
                status="QUEUE_FULL",
                error_detail="Reasoning worker queue is saturated.",
                now_utc=now,
            )
            self._writer.submit(unit)
            return SubmitResult(
                accepted=False,
                request_id=request.request_id,
                reason="QUEUE_FULL",
            )

    def _worker_loop(self) -> None:
        """Main processing loop on background thread."""
        while self._running:
            try:
                item = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            if item is None or not self._running:
                break

            self._process_request(item)
            self._queue.task_done()

    def _process_request(self, request: ReasoningRequest) -> None:
        """Process one reasoning request through the full inference and grounding pipeline."""
        with self._in_flight_lock:
            self._in_flight_request_id = request.request_id

        self._tls.executing_reasoning = True
        now = self._clock.now_utc()
        outcome_id = f"out-{request.request_id}"


        try:
            # 1. Update status to IN_PROGRESS
            self._writer.submit(
                self._repository.update_request_status(
                    request.request_id,
                    status="IN_PROGRESS",
                    now_utc=now,
                )
            )

            deadline = self._clock.monotonic() + float(self._config.timeout_seconds)

            # 2. Assemble prompt
            prompt = render_prompt(request, request.package)

            # 3. Primary Inference
            raw_result = self._provider.infer(
                prompt,
                schema=RESPONSE_JSON_SCHEMA,
                deadline_monotonic=deadline,
            )

            retry_used = False
            raw_response_text = raw_result.raw_text

            if raw_result.status != ModelStatus.AVAILABLE or raw_response_text is None:
                final_status = raw_result.status
                empty_grounded = GroundedResponse(
                    evidence_state=EvidenceState.INSUFFICIENT,
                    claims=(),
                    conclusion=None,
                    missing_evidence=(),
                    recommended_investigations=(),
                    integrity=_empty_integrity(),
                )
                self._writer.submit(
                    self._repository.store_outcome(
                        outcome_id,
                        request.request_id,
                        status=final_status,
                        provider_id=self._provider.provider_id,
                        provider_version=self._provider.provider_version,
                        model_name=None,
                        model_digest=None,
                        grounded=empty_grounded,
                        raw_model_response=None,
                        elapsed_ms=raw_result.elapsed_ms,
                        now_utc=self._clock.now_utc(),
                    )
                )
                req_status = "TIMED_OUT" if final_status == ModelStatus.TIMED_OUT else "FAILED"
                self._writer.submit(
                    self._repository.update_request_status(
                        request.request_id,
                        status=req_status,
                        error_detail=f"Inference failed with status {final_status.value}",
                        now_utc=self._clock.now_utc(),
                    )
                )
                return

            # 4. Strict Schema Parsing
            outcome = parse_response(raw_response_text)

            # 5. Single-Attempt Retry Loop (§F.5.3)
            if isinstance(outcome, ParseRejection) and self._config.max_attempts >= 2:
                retry_feedback = render_retry_feedback(outcome)
                retry_prompt = render_prompt(
                    request,
                    request.package,
                    retry_feedback=retry_feedback,
                )
                retry_raw = self._provider.infer(
                    retry_prompt,
                    schema=RESPONSE_JSON_SCHEMA,
                    deadline_monotonic=deadline,
                )
                retry_used = True
                if retry_raw.status == ModelStatus.AVAILABLE and retry_raw.raw_text is not None:
                    raw_response_text = retry_raw.raw_text
                    outcome = parse_response(raw_response_text)

            if isinstance(outcome, ParseRejection):
                # Validation failed after retry
                empty_grounded = GroundedResponse(
                    evidence_state=EvidenceState.INSUFFICIENT,
                    claims=(),
                    conclusion=None,
                    missing_evidence=(),
                    recommended_investigations=(),
                    integrity=_empty_integrity(retry_used=retry_used),
                )

                self._writer.submit(
                    self._repository.store_outcome(
                        outcome_id,
                        request.request_id,
                        status=ModelStatus.VALIDATION_FAILED,
                        provider_id=self._provider.provider_id,
                        provider_version=self._provider.provider_version,
                        model_name=None,
                        model_digest=None,
                        grounded=empty_grounded,
                        raw_model_response=raw_response_text,
                        elapsed_ms=raw_result.elapsed_ms,
                        now_utc=self._clock.now_utc(),
                    )
                )
                self._writer.submit(
                    self._repository.update_request_status(
                        request.request_id,
                        status="FAILED",
                        error_detail=f"Response schema validation rejected: {outcome.reason.value}",
                        now_utc=self._clock.now_utc(),
                    )
                )
                return

            # 6. Grounding and Policy Capping (§F.6, §F.7)
            grounded = validate_claims(outcome, package=request.package)

            if retry_used:
                grounded = GroundedResponse(
                    evidence_state=grounded.evidence_state,
                    claims=grounded.claims,
                    conclusion=grounded.conclusion,
                    missing_evidence=grounded.missing_evidence,
                    recommended_investigations=grounded.recommended_investigations,
                    integrity=ReasoningIntegrity(
                        dropped_unknown_evidence_id=grounded.integrity.dropped_unknown_evidence_id,
                        dropped_no_surviving_reference=grounded.integrity.dropped_no_surviving_reference,
                        dropped_language_violation=grounded.integrity.dropped_language_violation,
                        downgraded_no_reference=grounded.integrity.downgraded_no_reference,
                        downgraded_causal_unsupported=grounded.integrity.downgraded_causal_unsupported,
                        downgraded_by_policy=grounded.integrity.downgraded_by_policy,
                        truncated_strings=grounded.integrity.truncated_strings,
                        retry_used=True,
                        cap_ids=grounded.integrity.cap_ids,
                    ),
                )

            # 7. Persist Outcome and Mark COMPLETED
            self._writer.submit(
                self._repository.store_outcome(
                    outcome_id,
                    request.request_id,
                    status=ModelStatus.AVAILABLE,
                    provider_id=self._provider.provider_id,
                    provider_version=self._provider.provider_version,
                    model_name=None,
                    model_digest=None,
                    grounded=grounded,
                    raw_model_response=raw_response_text,
                    elapsed_ms=raw_result.elapsed_ms,
                    now_utc=self._clock.now_utc(),
                )
            )
            self._writer.submit(
                self._repository.update_request_status(
                    request.request_id,
                    status="COMPLETED",
                    error_detail=None,
                    now_utc=self._clock.now_utc(),
                )
            )

        except Exception as e:
            # Crash guard — record FAILED in DB and never let thread die silently
            error_msg = str(e)
            empty_grounded = GroundedResponse(
                evidence_state=EvidenceState.INSUFFICIENT,
                claims=(),
                conclusion=None,
                missing_evidence=(),
                recommended_investigations=(),
                integrity=_empty_integrity(),
            )


            try:
                self._writer.submit(
                    self._repository.store_outcome(
                        outcome_id,
                        request.request_id,
                        status=ModelStatus.VALIDATION_FAILED,
                        provider_id=getattr(self._provider, "provider_id", "unknown"),
                        provider_version=getattr(self._provider, "provider_version", "unknown"),
                        model_name=None,
                        model_digest=None,
                        grounded=empty_grounded,
                        raw_model_response=None,
                        elapsed_ms=0,
                        now_utc=self._clock.now_utc(),
                    )
                )
                self._writer.submit(
                    self._repository.update_request_status(
                        request.request_id,
                        status="FAILED",
                        error_detail=f"Internal reasoning crash: {error_msg}",
                        now_utc=self._clock.now_utc(),
                    )
                )
            except Exception:
                pass
        finally:
            self._tls.executing_reasoning = False
            with self._in_flight_lock:
                self._in_flight_request_id = None
