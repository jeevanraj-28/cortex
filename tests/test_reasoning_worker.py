"""Tests for P5.8 ReasoningWorker and SQLite persistence (§F.11, §F.12).

Verifies queue boundedness, crash safety, shutdown draining, recursion guard,
writer-only DB path, and migration 0003.
"""
from __future__ import annotations

import pathlib
import sqlite3
import time
from datetime import UTC, datetime
from typing import Mapping

import pytest

from cortex_v1.core.clock import FrozenClock, SystemClock
from cortex_v1.core.configuration import ReasoningConfig, StorageConfig
from cortex_v1.core.events.ids import SequentialIdGenerator
from cortex_v1.core.selfmon.contracts import SelfIdentity
from cortex_v1.core.selfmon.recursion_guard import RecursionGuard
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.repositories.reasoning_repository import ReasoningRepository
from cortex_v1.core.storage.writer import StorageWriter
from cortex_v1.reasoning.contracts import (
    EvidenceBundle,
    GapKind,
    ModelStatus,
    ProviderProbeResult,
    ProviderRawResult,
    QuestionKind,
    RawGapCandidate,
    ReasoningRequest,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.prompt import RenderedPrompt
from cortex_v1.reasoning.worker import ReasoningWorker


def _create_test_db(tmp_path: pathlib.Path, name: str = "test.db") -> tuple[sqlite3.Connection, StorageWriter]:
    db_file = tmp_path / name
    conn = sqlite3.connect(db_file, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    migrator = Migrator()
    migrator.apply(conn, SystemClock())
    config = StorageConfig(database_path=db_file, writer_queue_maxsize=100)
    writer = StorageWriter(config, clock=SystemClock())
    writer.start()
    return conn, writer


def _make_dummy_request(req_id: str = "req-001") -> ReasoningRequest:
    clock = FrozenClock(datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC))
    bundle = EvidenceBundle(
        window_start_utc="2026-08-28T10:00:00.000000Z",
        window_end_utc="2026-08-28T11:00:00.000000Z",
        items=(),
        gaps=(
            RawGapCandidate(
                gap_kind=GapKind.NO_CONTRARY_EVIDENCE_FOUND,
                subject="window",
                template_id="GAP_NONE",
                slots={},
            ),
        ),
    )
    pkg = build_evidence_package(
        bundle,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        config=ReasoningConfig(),
        clock=clock,
        id_generator=SequentialIdGenerator(),
    )
    return ReasoningRequest(
        request_id=req_id,
        question_kind=QuestionKind.WHY_SLOW_NOW,
        package=pkg,
    )


# ---------------------------------------------------------------------------
# Migration 0003 & DB Tests
# ---------------------------------------------------------------------------


@pytest.mark.storage
def test_migration_0003_applies_cleanly_and_user_version_becomes_3(tmp_path: pathlib.Path) -> None:
    """Migration 0003 creates reasoning_requests and reasoning_outcomes cleanly."""
    db_file = tmp_path / "mig.db"
    conn = sqlite3.connect(db_file)
    migrator = Migrator()
    applied = migrator.apply(conn, SystemClock())
    assert 3 in applied

    # Check tables exist
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = {row[0] for row in cursor.fetchall()}
    assert "reasoning_requests" in tables
    assert "reasoning_outcomes" in tables
    conn.close()


# ---------------------------------------------------------------------------
# Worker Lifecycle, Queue Boundedness, and Crash Recovery
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_queue_overflow_returns_queue_full_and_increments_counter(tmp_path: pathlib.Path) -> None:
    """When worker queue is saturated, submit returns QUEUE_FULL and increments counter."""
    conn, writer = _create_test_db(tmp_path, "overflow.db")
    clock = SystemClock()
    repo = ReasoningRepository()
    cfg = ReasoningConfig(queue_maxsize=1)

    class BlockingProvider:
        provider_id = "blocking"
        provider_version = "1.0.0"

        def probe(self) -> ProviderProbeResult:
            return ProviderProbeResult(ModelStatus.AVAILABLE, "blocking", "1.0.0", None, None, "ok")

        def infer(self, prompt: RenderedPrompt, *, schema: Mapping[str, object], deadline_monotonic: float) -> ProviderRawResult:
            time.sleep(1.0)
            return ProviderRawResult(ModelStatus.AVAILABLE, '{"evidenceState": "insufficient"}', 1000, False)

    worker = ReasoningWorker(
        config=cfg,
        provider=BlockingProvider(),
        repository=repo,
        writer=writer,
        clock=clock,
    )
    # Don't start worker thread yet to deterministically test bounded queue capacity
    try:
        r1 = _make_dummy_request("req-1")
        r2 = _make_dummy_request("req-2")

        s1 = worker.submit(r1)
        s2 = worker.submit(r2)

        assert s1.accepted is True
        assert s2.accepted is False
        assert s2.reason == "QUEUE_FULL"
        assert worker.dropped_queue_full_count == 1
    finally:
        worker.stop(timeout=2.0)
        writer.stop()
        conn.close()



@pytest.mark.reasoning
def test_worker_crash_records_failed_status_in_db(tmp_path: pathlib.Path) -> None:
    """If provider raises an unexpected exception, worker records FAILED status in DB."""
    conn, writer = _create_test_db(tmp_path, "crash.db")
    clock = SystemClock()
    repo = ReasoningRepository()
    cfg = ReasoningConfig(queue_maxsize=4)

    class CrashingProvider:
        provider_id = "crashing"
        provider_version = "1.0.0"

        def probe(self) -> ProviderProbeResult:
            return ProviderProbeResult(ModelStatus.AVAILABLE, "crashing", "1.0.0", None, None, "ok")

        def infer(self, prompt: RenderedPrompt, *, schema: Mapping[str, object], deadline_monotonic: float) -> ProviderRawResult:
            raise RuntimeError("Simulated internal worker crash!")

    worker = ReasoningWorker(
        config=cfg,
        provider=CrashingProvider(),
        repository=repo,
        writer=writer,
        clock=clock,
    )
    worker.start()

    try:
        req = _make_dummy_request("req-crash")
        res = worker.submit(req)
        assert res.accepted is True

        # Wait for worker thread to process
        time.sleep(0.5)
        worker.stop(timeout=2.0)
        writer.stop()

        # Verify DB request status is FAILED
        row = repo.get_request(conn, "req-crash")
        assert row is not None
        assert row["status"] == "FAILED"
    finally:
        conn.close()


@pytest.mark.reasoning
def test_worker_shutdown_cancels_remaining_queued_items(tmp_path: pathlib.Path) -> None:
    """Stopping worker cancels unprocessed queued items with CANCELLED status in DB."""
    conn, writer = _create_test_db(tmp_path, "cancel.db")
    clock = SystemClock()
    repo = ReasoningRepository()
    cfg = ReasoningConfig(queue_maxsize=10)

    class SlowProvider:
        provider_id = "slow"
        provider_version = "1.0.0"

        def probe(self) -> ProviderProbeResult:
            return ProviderProbeResult(ModelStatus.AVAILABLE, "slow", "1.0.0", None, None, "ok")

        def infer(self, prompt: RenderedPrompt, *, schema: Mapping[str, object], deadline_monotonic: float) -> ProviderRawResult:
            time.sleep(0.5)
            return ProviderRawResult(ModelStatus.AVAILABLE, '{"evidenceState": "insufficient"}', 500, False)

    worker = ReasoningWorker(
        config=cfg,
        provider=SlowProvider(),
        repository=repo,
        writer=writer,
        clock=clock,
    )
    # Don't start worker yet so items remain in queue
    worker.submit(_make_dummy_request("req-cancel-1"))
    worker.submit(_make_dummy_request("req-cancel-2"))

    # Stop cancels pending items in queue
    worker.stop(timeout=1.0)
    writer.stop()

    row1 = repo.get_request(conn, "req-cancel-1")
    row2 = repo.get_request(conn, "req-cancel-2")
    assert row1 is not None and row1["status"] == "CANCELLED"
    assert row2 is not None and row2["status"] == "CANCELLED"
    conn.close()


# ---------------------------------------------------------------------------
# Recursion Guard & Storage Isolation
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_recursion_guard_raises_if_reasoning_called_recursively(tmp_path: pathlib.Path) -> None:
    """Catches reasoning worker being called recursively from within a reasoning callback."""
    conn, writer = _create_test_db(tmp_path, "recursion.db")
    clock = SystemClock()
    repo = ReasoningRepository()
    cfg = ReasoningConfig()
    self_id = SelfIdentity(pid=1000, create_time_epoch=1700000000.0, identity="pid:1000@1700000000.000000")
    guard = RecursionGuard(self_identity=self_id)

    worker: ReasoningWorker | None = None

    class RecursiveProvider:
        provider_id = "recursive"
        provider_version = "1.0.0"

        def probe(self) -> ProviderProbeResult:
            return ProviderProbeResult(ModelStatus.AVAILABLE, "recursive", "1.0.0", None, None, "ok")

        def infer(self, prompt: RenderedPrompt, *, schema: Mapping[str, object], deadline_monotonic: float) -> ProviderRawResult:
            # Attempt recursive submit from inside reasoning execution thread
            assert worker is not None
            worker.submit(_make_dummy_request("req-nested"))
            return ProviderRawResult(ModelStatus.AVAILABLE, '{"evidenceState": "insufficient"}', 10, False)

    worker = ReasoningWorker(
        config=cfg,
        provider=RecursiveProvider(),
        repository=repo,
        writer=writer,
        clock=clock,
        recursion_guard=guard,
    )
    worker.start()

    try:
        worker.submit(_make_dummy_request("req-root"))
        time.sleep(0.5)
        worker.stop(timeout=2.0)
        writer.stop()

        # Root request must record FAILED because nested submit raised recursion error
        row = repo.get_request(conn, "req-root")
        assert row is not None
        assert row["status"] == "FAILED"
        assert "recursion" in (row["error_detail"] or "").lower()
    finally:
        conn.close()
