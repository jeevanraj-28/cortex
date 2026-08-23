"""Tests for MetricSeriesBuffer bounded capacity, LRU key eviction, and ring eviction.
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.core.events.metric_series import (
    MetricSample,
    MetricSeriesBuffer,
)


def test_metric_series_buffer_append_and_recent() -> None:
    buf = MetricSeriesBuffer(max_samples_per_key=3, max_keys=2)
    sample1 = MetricSample("obs-1", 100.0, datetime(2026, 8, 23, 12, 0, tzinfo=UTC), 10.0)
    sample2 = MetricSample("obs-2", 101.0, datetime(2026, 8, 23, 12, 1, tzinfo=UTC), 20.0)
    buf.append("cpu", sample1)
    buf.append("cpu", sample2)

    recent = buf.recent("cpu", limit=10)
    assert len(recent) == 2
    assert recent[0] == sample1
    assert recent[1] == sample2


def test_metric_series_buffer_evicts_oldest_sample_when_key_full() -> None:
    buf = MetricSeriesBuffer(max_samples_per_key=2, max_keys=2)
    sample1 = MetricSample("obs-1", 100.0, datetime(2026, 8, 23, 12, 0, tzinfo=UTC), 10.0)
    sample2 = MetricSample("obs-2", 101.0, datetime(2026, 8, 23, 12, 1, tzinfo=UTC), 20.0)
    sample3 = MetricSample("obs-3", 102.0, datetime(2026, 8, 23, 12, 2, tzinfo=UTC), 30.0)

    buf.append("cpu", sample1)
    buf.append("cpu", sample2)
    buf.append("cpu", sample3)

    recent = buf.recent("cpu", limit=10)
    assert len(recent) == 2
    assert recent[0] == sample2
    assert recent[1] == sample3
    assert buf.stats()["sample_evictions"] == 1


def test_metric_series_buffer_evicts_lru_key_when_keys_full() -> None:
    buf = MetricSeriesBuffer(max_samples_per_key=5, max_keys=2)
    s1 = MetricSample("obs-1", 100.0, datetime(2026, 8, 23, 12, 0, tzinfo=UTC), 1.0)
    s2 = MetricSample("obs-2", 101.0, datetime(2026, 8, 23, 12, 1, tzinfo=UTC), 2.0)
    s3 = MetricSample("obs-3", 102.0, datetime(2026, 8, 23, 12, 2, tzinfo=UTC), 3.0)

    buf.append("key1", s1)
    buf.append("key2", s2)
    # Access key1 so key2 becomes LRU
    _ = buf.recent("key1", limit=1)
    buf.append("key3", s3)

    assert len(buf.recent("key1", limit=5)) == 1
    assert len(buf.recent("key3", limit=5)) == 1
    assert len(buf.recent("key2", limit=5)) == 0  # key2 was evicted
    assert buf.stats()["key_evictions"] == 1
