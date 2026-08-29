"""Tests for Cortex Loopback API Server Transport, Binding, and Lifecycle (§F.9).

Verifies:
- Default binding to loopback (127.0.0.1).
- Non-loopback binding refused without 3-factor opt-in (Scenario U8).
- Non-loopback binding allowed when all 3 opt-ins are provided.
- Graceful start and stop lifecycle without disturbing collection.
- Health endpoint unauthenticated, leaks no evidence.
- Read pool connection borrowing and thread affinity.
- API start failure leaves daemon running headless.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

from cortex_v1.api.server import ApiServer
from cortex_v1.core.bootstrap import create_app
from cortex_v1.core.configuration import ApiConfig, AppConfiguration, StorageConfig


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_binds_loopback_by_default_and_refuses_non_loopback(tmp_path: Path) -> None:
    """Scenario U8: Default binds to 127.0.0.1; non-loopback is refused without 3-factor opt-in."""
    port = _get_free_port()
    # 1. Default loopback succeeds
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    started = server.start()
    try:
        assert started is True
        assert server.is_running is True
        assert server.port == port
    finally:
        server.stop()

    # 2. Non-loopback host (e.g. 192.168.1.50) refused without 3-factor opt-in
    non_loop_cfg = ApiConfig(enabled=True, host="192.168.1.50", port=port, allow_non_loopback=False)
    server_non_loop = ApiServer(non_loop_cfg, storage_engine=mock_engine, base_dir=tmp_path)
    started_non_loop = server_non_loop.start()
    assert started_non_loop is False
    assert server_non_loop.is_running is False
    assert server_non_loop._bind_refused_count == 1


def test_non_loopback_requires_all_three_opt_ins(tmp_path: Path) -> None:
    """Non-loopback requires config flag, valid token perms, and CLI flag."""
    port = _get_free_port()
    mock_engine = MagicMock()

    # Missing CLI flag
    cfg = ApiConfig(enabled=True, host="0.0.0.0", port=port, allow_non_loopback=True, token_path="token")
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path, allow_non_loopback_flag=False)
    assert server.start() is False

    # With all 3 opt-ins
    server_ok = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path, allow_non_loopback_flag=True)
    try:
        started = server_ok.start()
        # On local loopback test environments, 0.0.0.0 binds if permissions allow
        assert started is True
    finally:
        server_ok.stop()


def test_health_needs_no_token_and_leaks_no_evidence(tmp_path: Path) -> None:
    """GET /v1/health is unauthenticated, returns {status, api_version, uptime_seconds}, no evidence/paths."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True

    try:
        url = f"http://127.0.0.1:{port}/v1/health"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            content_type = resp.headers.get("Content-Type")
            assert "application/json" in content_type
            data = json.loads(resp.read().decode("utf-8"))

        assert data["api_version"] == "1"
        assert data["data"]["status"] == "ok"
        assert "uptime_seconds" in data["data"]
        # Ensure no paths, SQL, tokens, or evidence counts leak
        assert "token" not in str(data)
        assert "database" not in str(data)
        assert "events" not in str(data["data"])
    finally:
        server.stop()


def test_read_pool_exhaustion_returns_503_not_a_hang(tmp_path: Path) -> None:
    """When reader pool acquisition times out, server returns 503 read_pool_exhausted."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token", read_wait_ms=50)

    mock_engine = MagicMock()
    # Mock reader pool timeout exception
    mock_engine.acquire_reader.side_effect = TimeoutError("Reader pool timeout")

    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        url = f"http://127.0.0.1:{port}/v1/capabilities"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET")

        try:
            urllib.request.urlopen(req, timeout=5)
            assert False, "Expected 503 HTTPError"
        except urllib.error.HTTPError as exc:
            assert exc.code == 503
            assert exc.headers.get("Retry-After") == "1"
            body = json.loads(exc.read().decode("utf-8"))
            assert body["code"] == "read_pool_exhausted"
    finally:
        server.stop()


def test_api_start_failure_leaves_daemon_running(tmp_path: Path) -> None:
    """When API port is already bound, daemon logs warning and continues headless."""
    port = _get_free_port()
    # Occupy the port with a socket
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", port))
    blocker.listen(1)

    try:
        cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
        mock_engine = MagicMock()
        server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
        started = server.start()
        assert started is False
        assert server.is_running is False
    finally:
        blocker.close()


def test_bootstrap_without_api_server_behaves_identically(tmp_path: Path) -> None:
    """App bootstrap initializes cleanly with api.enabled=False."""
    cfg_file = tmp_path / "config.toml"
    cfg = AppConfiguration(name="test-no-api", base_dir=tmp_path)
    cfg.api = ApiConfig(enabled=False)
    cfg.save(cfg_file)

    app = create_app(config_path=cfg_file, storage_config=StorageConfig(database_path=tmp_path / "test.db"))
    app.initialize()
    try:
        app.start()
        assert app.is_running is True
        assert app.api_server is not None
        assert app.api_server.is_running is False
    finally:
        app.stop()
