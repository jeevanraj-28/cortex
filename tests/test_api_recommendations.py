"""Tests for Recommendations HTTP API endpoints (§F.14, P5.12)."""
from __future__ import annotations

import json
import sqlite3
import urllib.request
from pathlib import Path

import pytest

from cortex_v1.api.server import ApiServer
from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ApiConfig, StorageConfig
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


def _get_free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def running_server(tmp_path: Path) -> tuple[ApiServer, str, str]:
    port = _get_free_port()
    db_path = tmp_path / "cortex.db"
    storage_cfg = StorageConfig(database_path=db_path)
    engine = StorageEngine(storage_cfg, clock=FrozenClock())
    engine.start()

    # Seed recommendations via direct read-write sqlite connection
    with sqlite3.connect(db_path) as seed_conn:
        repo = RecommendationRepository(seed_conn)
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
            RecommendationRecord(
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
            ),
        ))

    token_file = tmp_path / "token"
    token_file.write_text("test-token-1234567890", encoding="utf-8")

    api_cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path=str(token_file))
    server = ApiServer(api_cfg, storage_engine=engine, base_dir=tmp_path)
    assert server.start() is True
    token = "test-token-1234567890"
    base_url = f"http://127.0.0.1:{port}"

    yield server, base_url, token
    server.stop()
    engine.stop()




@pytest.mark.api
def test_get_recommendations_list_endpoint(running_server: tuple[ApiServer, str, str]) -> None:
    """GET /v1/recommendations returns list envelope with items and pagination."""
    _, base_url, token = running_server
    req = urllib.request.Request(
        f"{base_url}/v1/recommendations",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        envelope = json.loads(resp.read().decode("utf-8"))
        assert "data" in envelope
        data = envelope["data"]
        assert "items" in data
        assert len(data["items"]) == 2


@pytest.mark.api
def test_get_recommendation_by_id_endpoint(running_server: tuple[ApiServer, str, str]) -> None:
    """GET /v1/recommendations/{id} returns 200 with record or 404."""
    _, base_url, token = running_server
    req = urllib.request.Request(
        f"{base_url}/v1/recommendations/rec-0001",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        envelope = json.loads(resp.read().decode("utf-8"))
        assert "data" in envelope
        data = envelope["data"]
        assert data["recommendation_row_id"] == "rec-0001"
        assert data["risk_tier"] == "investigate"

    req_404 = urllib.request.Request(
        f"{base_url}/v1/recommendations/rec-unknown",
        headers={"Authorization": f"Bearer {token}"},
    )
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(req_404)
    assert exc_info.value.code == 404
