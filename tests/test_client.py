"""Unit tests for Cortex HTTP Client package and FakeTransport (§F.10).
"""
from __future__ import annotations

import socket
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cortex_v1.api.routes import ApiRouter
from cortex_v1.api.server import ApiServer
from cortex_v1.client.api_client import CortexClient
from cortex_v1.client.errors import (
    CortexAuthError,
)
from cortex_v1.client.fake_transport import FakeTransport
from cortex_v1.client.http_transport import HttpTransport
from cortex_v1.core.configuration import ApiConfig


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_client_with_http_transport(tmp_path: Path) -> None:
    """CortexClient queries all endpoints over real HttpTransport."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        client = CortexClient(base_url=f"http://127.0.0.1:{port}", token=token)

        # 1. Health
        health = client.health()
        assert health["status"] == "ok"

        # 2. Capabilities
        caps = client.capabilities()
        assert len(caps) > 0

        # 3. Observers
        obs = client.observers()
        assert len(obs) > 0

        # 4. System summary
        summary = client.system_summary(window_seconds=300)
        assert "cpu" in summary

        # 5. Top processes
        procs = client.processes_top(limit=5)
        assert len(procs) > 0

        # 6. Timeline
        tl = client.timeline()
        assert "data" in tl

        # 7. Event detail
        ev = client.event("evt-1")
        assert ev["event_id"] == "evt-1"

        # 8. Detections
        det = client.detections()
        assert "data" in det

        # 9. Episodes
        eps = client.episodes()
        assert "data" in eps

        # 10. Episode detail
        ep = client.episode("ep-1")
        assert ep["episode_id"] == "ep-1"

        # 11. Evidence
        ev_item = client.evidence("ev-1")
        assert ev_item["resolution"] == "resolved"

        # 12. Self metrics
        sm = client.self_metrics()
        assert "metrics" in sm

        # 13. Explain range & episode
        from datetime import timedelta
        now = datetime.now(tz=UTC)
        exp_range = client.explain_range(now - timedelta(minutes=15), now)
        assert "explanation_id" in exp_range or "outcome_level" in exp_range

        exp_ep = client.explain_episode("ep-1")
        assert "explanation_id" in exp_ep or "outcome_level" in exp_ep
    finally:
        server.stop()


def test_client_with_fake_transport() -> None:
    """CortexClient operates with FakeTransport without opening any sockets."""
    srv = MagicMock()
    srv.start_time = 100.0
    router = ApiRouter(srv)
    fake_transport = FakeTransport(router=router)
    client = CortexClient(transport=fake_transport)

    # Health
    health = client.health()
    assert health["status"] == "ok"

    # Capabilities
    caps = client.capabilities()
    assert len(caps) == 5

    # Evidence resolution
    ev = client.evidence("pruned-ref")
    assert ev["resolution"] == "unresolved"
    assert ev["unresolved_reason"] == "pruned_by_retention"


def test_client_rejects_non_loopback_url_by_default() -> None:
    """HttpTransport rejects non-loopback URLs unless allow_non_loopback=True."""
    with pytest.raises(ValueError, match="refuses non-loopback host"):
        HttpTransport(base_url="http://192.168.1.50:8787", allow_non_loopback=False)

    # Allowed when explicitly opted-in
    transport = HttpTransport(base_url="http://192.168.1.50:8787", allow_non_loopback=True)
    assert transport.allow_non_loopback is True


def test_client_auth_error_handling(tmp_path: Path) -> None:
    """Client raises CortexAuthError on invalid token."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True

    try:
        bad_client = CortexClient(base_url=f"http://127.0.0.1:{port}", token="bad-token")
        with pytest.raises(CortexAuthError) as exc_info:
            bad_client.capabilities()
        assert exc_info.value.status_code == 401
    finally:
        server.stop()
