"""Bounded ring buffer for metric time-series data.

Maintains bounded FIFO samples per metric key and bounded keys with LRU eviction.
Used by spike detectors and other rules requiring historical raw samples.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

__all__ = [
    "MetricSample",
    "MetricSeriesBuffer",
]


@dataclass(frozen=True, slots=True)
class MetricSample:
    """A single numeric observation sample in a time series."""

    observation_id: str
    monotonic_ts: float
    occurred_at_utc: datetime
    value: float


class MetricSeriesBuffer:
    """Bounded, key-partitioned metric series buffer with LRU key eviction."""

    def __init__(self, *, max_samples_per_key: int = 120, max_keys: int = 100) -> None:
        if max_samples_per_key <= 0:
            raise ValueError(f"max_samples_per_key must be > 0, got {max_samples_per_key}")
        if max_keys <= 0:
            raise ValueError(f"max_keys must be > 0, got {max_keys}")
        self._max_samples: int = max_samples_per_key
        self._max_keys: int = max_keys
        self._series: OrderedDict[str, deque[MetricSample]] = OrderedDict()
        self._sample_evictions: int = 0
        self._key_evictions: int = 0

    def append(self, key: str, sample: MetricSample) -> None:
        """Append a metric sample under the given key."""
        if key in self._series:
            self._series.move_to_end(key)
        else:
            if len(self._series) >= self._max_keys:
                self._series.popitem(last=False)
                self._key_evictions += 1
            self._series[key] = deque()

        queue = self._series[key]
        if len(queue) >= self._max_samples:
            queue.popleft()
            self._sample_evictions += 1
        queue.append(sample)

    def recent(self, key: str, *, limit: int = 60) -> tuple[MetricSample, ...]:
        """Return the most recent samples for a key in insertion order (newest last)."""
        if key not in self._series:
            return ()
        self._series.move_to_end(key)
        queue = self._series[key]
        if limit <= 0:
            return ()
        if limit >= len(queue):
            return tuple(queue)
        # Take the last `limit` items
        return tuple(list(queue)[-limit:])

    def stats(self) -> Mapping[str, int]:
        """Return eviction statistics."""
        return {
            "total_keys": len(self._series),
            "sample_evictions": self._sample_evictions,
            "key_evictions": self._key_evictions,
        }
