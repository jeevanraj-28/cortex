"""Tests for CLI cortex recommendations list|show commands (§F.14, P5.12)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from click.testing import CliRunner

from cortex_v1.cli import cli
from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.storage.engine import StorageEngine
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
def populated_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "cortex.db"
    storage_cfg = StorageConfig(database_path=db_path)
    engine = StorageEngine(storage_cfg, clock=FrozenClock())
    engine.start()
    engine.stop()

    with sqlite3.connect(db_path) as conn:
        repo = RecommendationRepository(conn)
        repo.insert_recommendations_batch((
            RecommendationRecord(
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
            ),
        ))
    return db_path


@pytest.mark.reasoning
def test_cli_recommendations_list_json(populated_db: Path) -> None:
    """cortex recommendations list --json prints valid JSON envelope."""
    runner = CliRunner()
    res = runner.invoke(cli, ["recommendations", "list", "--json"], obj={"db": str(populated_db)})
    assert res.exit_code == 0
    data = json.loads(res.output)
    assert "items" in data
    assert len(data["items"]) == 1
    assert data["items"][0]["recommendation_row_id"] == "rec-0001"


@pytest.mark.reasoning
def test_cli_recommendations_show(populated_db: Path) -> None:
    """cortex recommendations show <id> renders detailed view."""
    runner = CliRunner()
    res = runner.invoke(cli, ["recommendations", "show", "rec-0001"], obj={"db": str(populated_db)})
    assert res.exit_code == 0
    assert "rec-0001" in res.output
    assert "INVESTIGATE" in res.output
    assert "worker.exe" in res.output
