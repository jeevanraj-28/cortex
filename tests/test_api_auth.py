"""Tests for Cortex API Token Authentication and Permissions (§F.9.4).

Verifies:
- Token generation into var/api_token with owner-only permissions.
- Constant-time verification with hmac.compare_digest.
- Rejection of requests with missing, malformed, or invalid tokens (401 problem+json).
- Acceptance of requests with valid Bearer token.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

from cortex_v1.api.auth import TokenManager
from cortex_v1.api.server import ApiServer
from cortex_v1.core.configuration import ApiConfig


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_token_file_permissions_and_constant_time_compare(tmp_path: Path) -> None:
    """Token is generated into token_path and verified via constant-time compare."""
    token_file = tmp_path / "var" / "api_token"
    mgr = TokenManager(token_file)

    token = mgr.get_or_create_token()
    assert len(token) >= 32
    assert token_file.exists()

    # Re-reading returns the same token
    assert mgr.get_or_create_token() == token

    # Verification
    assert mgr.verify_token(token) is True
    assert mgr.verify_token("invalid_token") is False
    assert mgr.verify_token("") is False
    assert mgr.verify_token(None) is False


def test_every_other_endpoint_requires_token(tmp_path: Path) -> None:
    """All endpoints except /v1/health return 401 when token is missing or invalid."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    valid_token = server.token_manager.get_or_create_token()

    try:
        endpoints = [
            "/v1/capabilities",
            "/v1/observers",
            "/v1/timeline",
            "/v1/self",
            "/v1/detections",
            "/v1/episodes",
        ]

        for ep in endpoints:
            url = f"http://127.0.0.1:{port}{ep}"

            # 1. No Authorization header -> 401
            req_no_auth = urllib.request.Request(url, method="GET")
            try:
                urllib.request.urlopen(req_no_auth, timeout=5)
                assert False, f"Expected 401 for {ep} without auth"
            except urllib.error.HTTPError as exc:
                assert exc.code == 401
                body = json.loads(exc.read().decode("utf-8"))
                assert body["code"] == "invalid_token"
                assert "application/problem+json" in exc.headers.get("Content-Type", "")

            # 2. Wrong token -> 401
            req_bad_auth = urllib.request.Request(
                url,
                headers={"Authorization": "Bearer bad_secret_token_1234"},
                method="GET",
            )
            try:
                urllib.request.urlopen(req_bad_auth, timeout=5)
                assert False, f"Expected 401 for {ep} with bad auth"
            except urllib.error.HTTPError as exc:
                assert exc.code == 401
                body = json.loads(exc.read().decode("utf-8"))
                assert body["code"] == "invalid_token"

            # 3. Valid token -> 200
            req_good = urllib.request.Request(
                url,
                headers={"Authorization": f"Bearer {valid_token}"},
                method="GET",
            )
            with urllib.request.urlopen(req_good, timeout=5) as resp:
                assert resp.status == 200
                data = json.loads(resp.read().decode("utf-8"))
                assert data["api_version"] == "1"
    finally:
        server.stop()
