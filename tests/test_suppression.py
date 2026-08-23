"""Tests for AlertStormSuppressor duplicate collapse, recurrence tracking, and scope isolation.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.detection.suppression import AlertStormSuppressor


def _make_detection(
    rule_id: str = "spike.v1",
    scope_key: str = "metric:system.cpu.percent",
    detected_at_utc: datetime | None = None,
    evidence_id: str = "obs-001",
) -> Detection:
    now = detected_at_utc or datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    return Detection(
        detection_id=f"det-{rule_id}-{evidence_id}",
        rule_id=rule_id,
        rule_version="1.0.0",
        scope_key=scope_key,
        detected_at_utc=now,
        window_start_utc=now,
        window_end_utc=now,
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"Detection for {scope_key}",
        evidence=(EvidenceRef(EvidenceKind.OBSERVATION, evidence_id),),
        evidence_truncated=False,
        limitations=("Test limitation.",),
        recurrence_count=1,
        first_seen_utc=now,
        last_seen_utc=now,
    )


def test_suppressor_admits_first_detection_immediately() -> None:
    suppressor = AlertStormSuppressor(cooldown_seconds=60.0)
    t0 = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    det1 = _make_detection(detected_at_utc=t0, evidence_id="obs-1")

    admitted = suppressor.admit(det1)
    assert len(admitted) == 1
    assert admitted[0].recurrence_count == 1
    assert admitted[0].detection_id == det1.detection_id


def test_suppressor_suppresses_subsequent_detections_within_cooldown() -> None:
    suppressor = AlertStormSuppressor(cooldown_seconds=60.0)
    t0 = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(seconds=10.0)
    t2 = t0 + timedelta(seconds=20.0)

    det1 = _make_detection(detected_at_utc=t0, evidence_id="obs-1")
    det2 = _make_detection(detected_at_utc=t1, evidence_id="obs-2")
    det3 = _make_detection(detected_at_utc=t2, evidence_id="obs-3")

    adm1 = suppressor.admit(det1)
    adm2 = suppressor.admit(det2)
    adm3 = suppressor.admit(det3)

    assert len(adm1) == 1
    assert len(adm2) == 0  # suppressed
    assert len(adm3) == 0  # suppressed
    assert suppressor.stats()["total_suppressed"] == 2


def test_suppressor_tracks_distinct_scopes_independently() -> None:
    suppressor = AlertStormSuppressor(cooldown_seconds=60.0)
    t0 = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    det_cpu = _make_detection(scope_key="system:cpu", detected_at_utc=t0, evidence_id="obs-cpu")
    det_mem = _make_detection(scope_key="system:mem", detected_at_utc=t0, evidence_id="obs-mem")

    adm_cpu = suppressor.admit(det_cpu)
    adm_mem = suppressor.admit(det_mem)

    assert len(adm_cpu) == 1
    assert len(adm_mem) == 1
    assert adm_cpu[0].scope_key == "system:cpu"
    assert adm_mem[0].scope_key == "system:mem"


def test_suppressor_flush_emits_summary_with_updated_recurrence_count() -> None:
    suppressor = AlertStormSuppressor(cooldown_seconds=60.0)
    t0 = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(seconds=15.0)

    det1 = _make_detection(detected_at_utc=t0, evidence_id="obs-1")
    det2 = _make_detection(detected_at_utc=t1, evidence_id="obs-2")

    suppressor.admit(det1)
    suppressor.admit(det2)

    # Cooldown is 60s from last seen (t1 + 60s = t0 + 75s)
    # At t0 + 30s -> not expired yet
    flushed_early = suppressor.flush_expired(t0 + timedelta(seconds=30.0))
    assert len(flushed_early) == 0

    # At t0 + 80s -> expired
    flushed = suppressor.flush_expired(t0 + timedelta(seconds=80.0))
    assert len(flushed) == 1
    final_det = flushed[0]
    assert final_det.recurrence_count == 2
    assert final_det.first_seen_utc == t0
    assert final_det.last_seen_utc == t1
    assert len(final_det.evidence) == 2


def test_suppressor_bounds_evidence_buffer_and_marks_truncated() -> None:
    suppressor = AlertStormSuppressor(cooldown_seconds=60.0, max_evidence_per_scope=3)
    t0 = datetime(2026, 8, 23, 12, 0, 0, tzinfo=UTC)

    suppressor.admit(_make_detection(detected_at_utc=t0, evidence_id="obs-1"))
    for i in range(2, 7):  # 5 more detections -> total 6
        suppressor.admit(_make_detection(detected_at_utc=t0 + timedelta(seconds=i), evidence_id=f"obs-{i}"))

    flushed = suppressor.flush_expired(t0 + timedelta(seconds=100.0))
    assert len(flushed) == 1
    assert flushed[0].recurrence_count == 6
    assert len(flushed[0].evidence) == 3
    assert flushed[0].evidence_truncated is True
