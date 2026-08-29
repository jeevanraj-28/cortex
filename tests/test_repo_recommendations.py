"""Tests for RecommendationRepository and Migration 0004 (§F.10, §F.15.2, P5.12)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.repositories.recommendation_repository import (
    RecommendationRecord,
    RecommendationRepository,
)
from cortex_v1.recommendations.contracts import (
    RecommendationId,
    Reversibility,
    RiskTier,
)


@pytest.fixture
def db_conn(tmp_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(tmp_path / "test_recs.db")
    migrator = Migrator()
    migrator.apply(conn, FrozenClock())
    return conn


@pytest.mark.storage
def test_migration_0004_creates_table_and_indexes(db_conn: sqlite3.Connection) -> None:
    """Migration 0004 creates recommendations table and indexes."""
    cursor = db_conn.cursor()
    cursor.execute("PRAGMA table_info(recommendations);")
    cols = {row[1] for row in cursor.fetchall()}
    expected_cols = {
        "recommendation_row_id",
        "recommendation_id",
        "request_id",
        "created_at_utc",
        "package_fingerprint",
        "risk_tier",
        "reversibility",
        "template_id",
        "slots_json",
        "evidence_ids_json",
        "confidence_band",
        "stale_after_utc",
    }
    assert expected_cols.issubset(cols)

    cursor.execute("PRAGMA integrity_check;")
    assert cursor.fetchone()[0] == "ok"


@pytest.mark.storage
def test_recommendation_repo_insert_and_get_roundtrips(db_conn: sqlite3.Connection) -> None:
    """Inserting and reading a recommendation record returns an equal domain object."""
    repo = RecommendationRepository(db_conn)
    record = RecommendationRecord(
        recommendation_row_id="rec-0001",
        recommendation_id=RecommendationId.INSPECT_CO_OCCURRING_PROCESS.value,
        request_id="req-101",
        created_at_utc="2026-08-28T11:50:00.000000Z",
        package_fingerprint="fp-abc-123",
        risk_tier=RiskTier.INVESTIGATE.value,
        reversibility=Reversibility.NO_CHANGE.value,
        template_id="REC_INSPECT_PROCESS",
        slots={"process_name": "worker.exe"},
        evidence_ids=("ev-0001", "ev-0002"),
        confidence_band="medium",
        stale_after_utc="2026-08-28T12:50:00.000000Z",
    )

    repo.insert_recommendation(record)
    retrieved = repo.get_recommendation("rec-0001")

    assert retrieved is not None
    assert retrieved.recommendation_row_id == "rec-0001"
    assert retrieved.recommendation_id == RecommendationId.INSPECT_CO_OCCURRING_PROCESS.value
    assert retrieved.request_id == "req-101"
    assert retrieved.created_at_utc == "2026-08-28T11:50:00.000000Z"
    assert len(retrieved.created_at_utc) == 27
    assert len(retrieved.stale_after_utc) == 27
    assert retrieved.slots == {"process_name": "worker.exe"}
    assert retrieved.evidence_ids == ("ev-0001", "ev-0002")
    assert retrieved.risk_tier == RiskTier.INVESTIGATE.value
    assert retrieved.reversibility == Reversibility.NO_CHANGE.value


@pytest.mark.storage
def test_recommendation_repo_batch_insert_and_filter(db_conn: sqlite3.Connection) -> None:
    """Listing recommendations supports risk_tier and fresh_only filters."""
    repo = RecommendationRepository(db_conn)

    r1 = RecommendationRecord(
        recommendation_row_id="rec-0001",
        recommendation_id=RecommendationId.INSPECT_CO_OCCURRING_PROCESS.value,
        request_id="req-1",
        created_at_utc="2026-08-28T11:50:00.000000Z",
        package_fingerprint="fp-1",
        risk_tier=RiskTier.INVESTIGATE.value,
        reversibility=Reversibility.NO_CHANGE.value,
        template_id="REC_INSPECT_PROCESS",
        slots={"process_name": "worker.exe"},
        evidence_ids=("ev-0001",),
        confidence_band="low",
        stale_after_utc="2026-08-28T12:50:00.000000Z",
    )
    r2 = RecommendationRecord(
        recommendation_row_id="rec-0002",
        recommendation_id=RecommendationId.COLLECT_DIAGNOSTIC_BUNDLE.value,
        request_id="req-2",
        created_at_utc="2026-08-28T11:55:00.000000Z",
        package_fingerprint="fp-2",
        risk_tier=RiskTier.SAFE_DIAGNOSTIC.value,
        reversibility=Reversibility.NO_CHANGE.value,
        template_id="REC_COLLECT_DIAGNOSTIC",
        slots={"window_start": "2026-08-28T11:45:00.000000Z", "window_end": "2026-08-28T12:00:00.000000Z"},
        evidence_ids=("ev-0001", "ev-0002"),
        confidence_band="medium",
        stale_after_utc="2026-08-28T12:25:00.000000Z",
    )

    repo.insert_recommendations_batch((r1, r2))

    # Filter by risk_tier
    diag_recs, _ = repo.list_recommendations(risk_tier=RiskTier.SAFE_DIAGNOSTIC.value)
    assert len(diag_recs) == 1
    assert diag_recs[0].recommendation_row_id == "rec-0002"

    # Filter by fresh_only at 12:30 (r1 fresh, r2 stale)
    fresh_recs, _ = repo.list_recommendations(
        fresh_only=True,
        now_utc_str="2026-08-28T12:30:00.000000Z",
    )
    assert len(fresh_recs) == 1
    assert fresh_recs[0].recommendation_row_id == "rec-0001"
