"""Tests for P5.9 Reasoning API endpoints (§F.14).

Verifies POST /v1/reason, GET /v1/reason/{request_id}, and GET /v1/model/status.
"""
from __future__ import annotations

import pathlib
import socket
import time
from datetime import UTC, datetime, timedelta

import pytest

from cortex_v1.api.server import ApiServer
from cortex_v1.client.api_client import CortexClient
from cortex_v1.client.errors import CortexApiError, CortexAuthError
from cortex_v1.core.clock import DeterministicRandom, SystemClock
from cortex_v1.core.configuration import ApiConfig, ModelConfig, ReasoningConfig, StorageConfig
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.reasoning.contracts import ModelStatus
from cortex_v1.reasoning.providers.null import NullReasoner


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _setup_test_api(tmp_path: pathlib.Path) -> tuple[ApiServer, CortexClient, StorageEngine]:
    db_file = tmp_path / "test_api_reason.db"
    storage_cfg = StorageConfig(database_path=db_file)
    storage_engine = StorageEngine(storage_cfg, clock=SystemClock(), random_gen=DeterministicRandom())
    storage_engine.start()

    token_file = tmp_path / "api_token"
    token_file.write_text("test-token-1234567890", encoding="utf-8")

    port = _get_free_port()
    api_cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path=str(token_file))
    reasoning_cfg = ReasoningConfig()
    model_cfg = ModelConfig()

    server = ApiServer(
        config=api_cfg,
        storage_engine=storage_engine,
        base_dir=tmp_path,
        reasoning_config=reasoning_cfg,
        model_config=model_cfg,
        reasoning_provider=NullReasoner(),
    )
    assert server.start() is True

    client = CortexClient(base_url=f"http://127.0.0.1:{port}", token="test-token-1234567890")
    return server, client, storage_engine



@pytest.mark.api
@pytest.mark.reasoning
def test_reason_post_with_null_provider_returns_200_and_grounded_response(tmp_path: pathlib.Path) -> None:
    """POST /v1/reason with default NullReasoner returns 200 with provider_id='null'."""
    server, client, storage = _setup_test_api(tmp_path)
    try:
        now = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC)
        from_iso = (now - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
        to_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")

        res = client.reason(
            question_kind="why_slow_now",
            from_utc=from_iso,
            to_utc=to_iso,
        )
        assert res is not None
        assert res.get("provider_id") == "null"
        assert res.get("model_status") in ("available", "disabled", "not_configured")
        assert "claims" in res
        assert "evidence_state" in res
        assert "integrity" in res
    finally:
        server.stop()
        storage.stop()


@pytest.mark.api
@pytest.mark.reasoning
def test_reason_post_rejects_out_of_bounds_and_exceeding_max_range(tmp_path: pathlib.Path) -> None:
    """POST /v1/reason rejects invalid ranges before building packages."""
    server, client, storage = _setup_test_api(tmp_path)
    try:
        now = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC)

        # Reversed range: to <= from
        with pytest.raises(CortexApiError) as exc_info:
            client.reason(
                question_kind="why_slow_now",
                from_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                to_utc=(now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        assert exc_info.value.status_code == 400

        # Exceeding max range (e.g. > 86400 seconds)
        with pytest.raises(CortexApiError) as exc_info2:
            client.reason(
                question_kind="why_slow_now",
                from_utc=(now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                to_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        assert exc_info2.value.status_code == 400
    finally:
        server.stop()
        storage.stop()


@pytest.mark.api
@pytest.mark.reasoning
def test_reason_post_requires_authentication(tmp_path: pathlib.Path) -> None:
    """Unauthenticated POST /v1/reason returns 401."""
    server, _, storage = _setup_test_api(tmp_path)
    try:
        unauth_client = CortexClient(base_url=server.url, token="invalid-token")
        now = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC)
        with pytest.raises(CortexAuthError) as exc_info:
            unauth_client.reason(
                question_kind="why_slow_now",
                from_utc=(now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                to_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        assert exc_info.value.status_code == 401
    finally:
        server.stop()
        storage.stop()


@pytest.mark.api
@pytest.mark.reasoning
def test_reason_get_by_id_returns_stored_record_or_404(tmp_path: pathlib.Path) -> None:
    """GET /v1/reason/{request_id} returns 200 for existing request and 404 for unknown."""
    server, client, storage = _setup_test_api(tmp_path)
    try:
        now = datetime(2026, 8, 28, 12, 0, 0, tzinfo=UTC)

        # 404 for unknown
        with pytest.raises(CortexApiError) as exc_info:
            client.get_reason("unknown-req-id")
        assert exc_info.value.status_code == 404

        # Create one via POST
        created = client.reason(
            question_kind="why_slow_now",
            from_utc=(now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            to_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        req_id = created.get("request_id")
        assert req_id is not None

        time.sleep(0.05)
        fetched = client.get_reason(req_id)
        assert fetched["request_id"] == req_id
        assert fetched["provider_id"] == "null"

    finally:
        server.stop()
        storage.stop()


@pytest.mark.api
@pytest.mark.reasoning
def test_model_status_endpoint_returns_provider_metadata(tmp_path: pathlib.Path) -> None:
    """GET /v1/model/status returns provider and model status information."""
    server, client, storage = _setup_test_api(tmp_path)
    try:
        status_info = client.model_status()
        assert status_info is not None
        assert status_info.get("provider_id") == "null"
        assert "model_status" in status_info
        assert status_info["model_status"] == ModelStatus.AVAILABLE.value
    finally:
        server.stop()
        storage.stop()

