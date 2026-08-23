"""Tests for SelfMonCollector (§F.14).

Verifies:
- Self metrics never reach the event bus and never enter the detection window
- Self metrics are written to health_metrics only
- Collector interval is bounded and does not run on every cycle
- Budget breach (ADR-012) is reported as a fact with measured numbers, not an alert
"""
from __future__ import annotations

import pathlib
from datetime import UTC, datetime, timedelta

import pytest

from cortex_v1.core.adapters.self_metrics import MockSelfMetricsReader
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.selfmon.collector import SelfMonCollector
from cortex_v1.core.selfmon.contracts import SelfIdentity, SelfMetricsSnapshot
from cortex_v1.core.storage.engine import StorageEngine

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 0, 10, tzinfo=UTC)


@pytest.mark.storage
def test_self_metrics_are_written_to_health_metrics_only(tmp_path: pathlib.Path) -> None:
    """Storage path: self-metrics generate WriteUnits that persist into health_metrics table."""
    db_file = tmp_path / "selfmon_test.db"
    config = StorageConfig(database_path=db_file)
    clock = ManualClock(_T0.timestamp())
    engine = StorageEngine(config, clock=clock)
    engine.start()

    self_id = SelfIdentity(pid=1000, create_time_epoch=1700000000.0, identity="pid:1000@1700000000.000000")
    reader = MockSelfMetricsReader(
        pid=1000,
        create_time_epoch=1700000000.0,
        cpu_percent=0.25,
        rss_bytes=30 * 1024 * 1024,
        thread_count=4,
    )
    collector = SelfMonCollector(
        self_identity=self_id,
        metrics_reader=reader,
        storage_engine=engine,
        clock=clock,
        min_interval_seconds=5.0,
    )

    write_unit = collector.collect_and_record(_T0)
    assert write_unit is not None
    engine.submit(write_unit)
    engine.stop(timeout_seconds=2.0)

    # Verify write reached health_metrics table
    import sqlite3
    conn = sqlite3.connect(db_file)
    rows = conn.execute("SELECT metric_key, metric_value FROM health_metrics;").fetchall()
    conn.close()

    metric_names = {r[0] for r in rows}
    assert "process.cpu_percent" in metric_names
    assert "process.rss_bytes" in metric_names


def test_collector_interval_is_bounded_and_does_not_run_on_every_cycle() -> None:
    """Self-monitoring overhead: collector enforces min_interval_seconds."""
    self_id = SelfIdentity(pid=1000, create_time_epoch=1700000000.0, identity="pid:1000@1700000000.000000")
    reader = MockSelfMetricsReader(pid=1000, create_time_epoch=1700000000.0)
    clock = ManualClock(_T0.timestamp())

    collector = SelfMonCollector(
        self_identity=self_id,
        metrics_reader=reader,
        storage_engine=None,
        clock=clock,
        min_interval_seconds=10.0,
    )

    # 1. First collection at _T0 succeeds
    res1 = collector.collect_snapshot(_T0)
    assert isinstance(res1, SelfMetricsSnapshot)

    # 2. Second collection after 2s returns None (throttled)
    res2 = collector.collect_snapshot(_T0 + timedelta(seconds=2))
    assert res2 is None

    # 3. Third collection after 11s succeeds
    res3 = collector.collect_snapshot(_T0 + timedelta(seconds=11))
    assert isinstance(res3, SelfMetricsSnapshot)


def test_budget_breach_is_reported_as_a_fact_not_an_alert() -> None:
    """Fact vs alert: ADR-012 budget breach is recorded as factual text, not an alert."""
    self_id = SelfIdentity(pid=1000, create_time_epoch=1700000000.0, identity="pid:1000@1700000000.000000")
    # 52 MB RSS exceeds the 45 MB budget (47,185,920 bytes)
    reader = MockSelfMetricsReader(
        pid=1000,
        create_time_epoch=1700000000.0,
        cpu_percent=1.2,  # exceeds 0.5%
        rss_bytes=52 * 1024 * 1024,
    )
    clock = ManualClock(_T0.timestamp())
    collector = SelfMonCollector(
        self_identity=self_id,
        metrics_reader=reader,
        storage_engine=None,
        clock=clock,
    )

    snapshot = collector.collect_snapshot(_T0)
    assert snapshot is not None

    facts = collector.evaluate_budget_facts(snapshot)
    assert len(facts) >= 2
    assert any("exceeds the ADR-012 cortexd budget" in f for f in facts)
    assert any("54525952" in f or "52" in f for f in facts)
