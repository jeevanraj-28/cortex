"""Tests for CapabilityRepository."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.capability_probe import Capability, CapabilityProbeResult, CapabilityStatus
from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.capabilities import CapabilityRepository


@pytest.mark.storage
def test_capability_repository_upsert_probe_results(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_caps.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = CapabilityRepository()
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    probe_results = [
        CapabilityProbeResult(
            capability=Capability.SYSTEM_CPU_READ,
            status=CapabilityStatus.SUPPORTED,
            mechanism="psutil.cpu_times_percent",
            requires_elevation=False,
            reason="available",
        ),
        CapabilityProbeResult(
            capability=Capability.SYSTEM_MEMORY_READ,
            status=CapabilityStatus.SUPPORTED,
            mechanism="psutil.virtual_memory",
            requires_elevation=False,
            reason="available",
        ),
    ]

    unit = repo.upsert_probe_results(probe_results, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    rows = conn.execute("SELECT capability_id, status FROM capabilities ORDER BY capability_id ASC;").fetchall()
    assert len(rows) == 2
    assert rows[0] == (Capability.SYSTEM_CPU_READ.value, "SUPPORTED")
    assert rows[1] == (Capability.SYSTEM_MEMORY_READ.value, "SUPPORTED")
    conn.close()
