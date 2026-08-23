"""Tests for DetectionRepository write path and atomic evidence linkage."""
from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.detections import DetectionRepository


def _make_sample_detection(detection_id: str = "det-1") -> Detection:
    now = datetime(2026, 8, 23, 12, 0, 0, 0, tzinfo=UTC)
    return Detection(
        detection_id=detection_id,
        rule_id="rapid_spawn.v1",
        rule_version="1.0.0",
        scope_key="actor:pid:100@1.0",
        detected_at_utc=now,
        window_start_utc=now,
        window_end_utc=now,
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary="Rapid process spawning observed",
        evidence=(
            EvidenceRef(kind=EvidenceKind.EVENT, identifier="evt-1"),
            EvidenceRef(kind=EvidenceKind.OBSERVATION, identifier="obs-1"),
        ),
        evidence_truncated=False,
        limitations=("sampling gap",),
        recurrence_count=1,
        first_seen_utc=now,
        last_seen_utc=now,
    )


@pytest.mark.storage
def test_detection_and_its_evidence_links_are_written_in_one_transaction(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_det_links.db"
    config = StorageConfig(database_path=db_file)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()

    repo = DetectionRepository()
    det = _make_sample_detection("det-atomic")
    now = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    unit = repo.append(det, now)
    engine.submit(unit)
    engine.stop(timeout_seconds=2.0)

    conn = sqlite3.connect(db_file)
    det_row = conn.execute("SELECT detection_id, severity, confidence FROM detections WHERE detection_id='det-atomic';").fetchone()
    assert det_row is not None
    assert det_row[1] == "high"
    assert det_row[2] == "high"

    evidence_rows = conn.execute(
        "SELECT kind, identifier, position FROM evidence_links WHERE detection_id='det-atomic' ORDER BY position ASC;"
    ).fetchall()
    assert len(evidence_rows) == 2
    assert evidence_rows[0] == ("event", "evt-1", 0)
    assert evidence_rows[1] == ("observation", "obs-1", 1)
    conn.close()
