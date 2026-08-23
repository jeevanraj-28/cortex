"""Self-monitoring and recursion guard package (§F.14)."""
from __future__ import annotations

from cortex_v1.core.selfmon.collector import (
    ADR012_MAX_CPU_PERCENT,
    ADR012_MAX_RSS_BYTES,
    SelfMonCollector,
)
from cortex_v1.core.selfmon.contracts import (
    SelfIdentity,
    SelfMetricsSnapshot,
)
from cortex_v1.core.selfmon.recursion_guard import RecursionGuard

__all__ = [
    "SelfIdentity",
    "SelfMetricsSnapshot",
    "RecursionGuard",
    "SelfMonCollector",
    "ADR012_MAX_CPU_PERCENT",
    "ADR012_MAX_RSS_BYTES",
]
