"""Tests for self-metrics adapter (§F.14).

Verifies:
- Self-metrics reader correctly extracts current process identity with full create_time
- Unavailable metrics (like handles/file count without elevation) return None + explanatory note, never 0
- Self-metrics psutil adapter produces typed snapshots
"""
from __future__ import annotations

import os

from cortex_v1.core.adapters.self_metrics import (
    MockSelfMetricsReader,
    PsutilSelfMetricsReader,
)
from cortex_v1.core.selfmon.contracts import SelfIdentity


def test_self_metrics_reader_extracts_full_identity() -> None:
    """Identity test: self identity contains pid and microsecond-precision create time."""
    reader = PsutilSelfMetricsReader()
    ident = reader.get_self_identity()

    assert isinstance(ident, SelfIdentity)
    assert ident.pid == os.getpid()
    assert ident.create_time_epoch > 0.0
    assert ident.identity == f"pid:{ident.pid}@{ident.create_time_epoch:.6f}"


def test_unavailable_self_metric_is_none_with_a_note_not_zero() -> None:
    """Fabricated zeros: unavailable handle count is None with an explicit note, never 0."""
    reader = MockSelfMetricsReader(
        pid=1234,
        create_time_epoch=1700000000.123456,
        open_files_available=False,
    )
    metrics, notes = reader.get_process_metrics()
    assert metrics["open_file_count"] is None
    assert any("open_file_count" in note for note in notes)


def test_self_metrics_live_psutil_inspection() -> None:
    """Live system inspection: PsutilSelfMetricsReader returns actual process stats."""
    reader = PsutilSelfMetricsReader()
    metrics, notes = reader.get_process_metrics()

    assert "process_cpu_percent" in metrics
    assert "process_rss_bytes" in metrics
    assert "thread_count" in metrics
    assert isinstance(notes, list)
    if metrics["process_rss_bytes"] is not None:
        assert metrics["process_rss_bytes"] > 0
    if metrics["thread_count"] is not None:
        assert metrics["thread_count"] >= 1
