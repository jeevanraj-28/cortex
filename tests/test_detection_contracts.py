"""Tests for Detection dataclass contracts, validation invariants, and immutability.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)


def _make_detection(
    detection_id: str = "det-001",
    rule_id: str = "spike.v1",
    rule_version: str = "1.0.0",
    scope_key: str = "system:cpu",
    detected_at_utc: datetime | None = None,
    window_start_utc: datetime | None = None,
    window_end_utc: datetime | None = None,
    severity: Severity = Severity.HIGH,
    confidence: Confidence = Confidence.HIGH,
    summary: str = "CPU utilization exceeded 3-sigma baseline.",
    evidence: tuple[EvidenceRef, ...] = (EvidenceRef(EvidenceKind.EVENT, "evt-001"),),
    evidence_truncated: bool = False,
    limitations: tuple[str, ...] = ("Baseline covers 60 samples from current lifetime only.",),
    recurrence_count: int = 1,
    first_seen_utc: datetime | None = None,
    last_seen_utc: datetime | None = None,
) -> Detection:
    now = datetime(2026, 8, 23, 12, 5, 0, tzinfo=UTC)
    return Detection(
        detection_id=detection_id,
        rule_id=rule_id,
        rule_version=rule_version,
        scope_key=scope_key,
        detected_at_utc=detected_at_utc or now,
        window_start_utc=window_start_utc or datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC),
        window_end_utc=window_end_utc or now,
        severity=severity,
        confidence=confidence,
        summary=summary,
        evidence=evidence,
        evidence_truncated=evidence_truncated,
        limitations=limitations,
        recurrence_count=recurrence_count,
        first_seen_utc=first_seen_utc or now,
        last_seen_utc=last_seen_utc or now,
    )


def test_detection_rejects_empty_evidence() -> None:
    with pytest.raises(ValueError, match="evidence"):
        _make_detection(evidence=())


def test_detection_rejects_empty_limitations() -> None:
    with pytest.raises(ValueError, match="limitations"):
        _make_detection(limitations=())


def test_detection_rejects_inverted_window() -> None:
    start = datetime(2026, 8, 23, 12, 5, 0, tzinfo=UTC)
    end = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="window_start_utc"):
        _make_detection(window_start_utc=start, window_end_utc=end)


def test_detection_rejects_recurrence_count_less_than_one() -> None:
    with pytest.raises(ValueError, match="recurrence_count"):
        _make_detection(recurrence_count=0)


def test_detection_rejects_naive_datetime() -> None:
    naive_dt = datetime(2026, 8, 23, 12, 0, 0)
    with pytest.raises(ValueError, match="detected_at_utc"):
        _make_detection(detected_at_utc=naive_dt)


def test_detection_is_frozen_and_hashable() -> None:
    det = _make_detection()
    with pytest.raises(AttributeError):
        det.detection_id = "new_id"  # type: ignore[misc]
    assert hash(det) == hash(det)
    {det}
