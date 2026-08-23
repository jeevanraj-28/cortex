"""Tests for RecursionGuard (§F.14).

Verifies:
- Own process full identity is recognized and suppressed
- Suppressed self-events are counted
- Guard matches on full identity, NOT bare PID (so reused PIDs with new create times are never suppressed)
"""
from __future__ import annotations

from cortex_v1.core.selfmon.contracts import SelfIdentity
from cortex_v1.core.selfmon.recursion_guard import RecursionGuard


def test_guard_matches_on_full_identity_not_bare_pid() -> None:
    """PID-reuse protection: unrelated process that reused the same PID is not suppressed."""
    self_id = SelfIdentity(pid=500, create_time_epoch=1700000000.0, identity="pid:500@1700000000.000000")
    guard = RecursionGuard(self_identity=self_id)

    # 1. Exact match is recognized as self
    assert guard.is_self("pid:500@1700000000.000000") is True

    # 2. Bare PID string is not self
    assert guard.is_self("500") is False

    # 3. Same PID with different create time (reused PID) is NOT self
    assert guard.is_self("pid:500@1700005000.000000") is False

    # 4. None / unrelated
    assert guard.is_self(None) is False
    assert guard.is_self("pid:999@1700000000.000000") is False


def test_suppressed_self_events_are_counted_not_silent() -> None:
    """Invisible filtering: every suppression increments the counter."""
    self_id = SelfIdentity(pid=500, create_time_epoch=1700000000.0, identity="pid:500@1700000000.000000")
    guard = RecursionGuard(self_identity=self_id)

    assert guard.suppressed_count() == 0
    guard.record_suppression()
    guard.record_suppression()
    assert guard.suppressed_count() == 2
