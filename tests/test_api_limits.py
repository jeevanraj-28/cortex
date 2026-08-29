"""Tests for Cortex API Request Limits, Body Caps, and Saturation Guards (§F.9.6).

Verifies:
- Headers exceeding 8 KiB are rejected with 431 headers_too_large.
- Bodies exceeding 64 KiB are rejected with 413 body_too_large.
- Query limit parameter exceeding 500 is rejected with 400 limit_exceeded.
- Worker saturation returns 503 server_busy.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

from cortex_v1.api.server import ApiServer
from cortex_v1.core.configuration import ApiConfig


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_oversized_body_and_header_rejected_with_problem_json(tmp_path: Path) -> None:
    """Headers > 8 KiB yield 431; body > 64 KiB yields 413."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        # 1. Test oversized headers via raw socket (HTTP client libraries may block >8KiB)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.connect(("127.0.0.1", port))
            huge_header = "X-Oversized: " + ("A" * 9000) + "\r\n"
            raw_req = (
                f"GET /v1/health HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"{huge_header}\r\n"
            ).encode("utf-8")
            s.sendall(raw_req)
            response = s.recv(4096).decode("utf-8", errors="replace")
            assert "431" in response or "headers_too_large" in response

        # 2. Test oversized body (> 64 KiB) on POST /v1/explain
        url = f"http://127.0.0.1:{port}/v1/explain"
        huge_body = json.dumps({"scope": {"kind": "range", "from_utc": "2026-08-23T16:00:00Z", "to_utc": "2026-08-23T16:20:00Z", "blob": "X" * 70000}}).encode("utf-8")
        req_huge_body = urllib.request.Request(
            url,
            data=huge_body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            urllib.request.urlopen(req_huge_body, timeout=5)
            assert False, "Expected 413 HTTPError"
        except urllib.error.HTTPError as exc:
            assert exc.code == 413
            body = json.loads(exc.read().decode("utf-8"))
            assert body["code"] == "body_too_large"
    finally:
        server.stop()


def test_limit_param_exceeded_returns_400(tmp_path: Path) -> None:
    """Query parameter limit > 500 returns 400 limit_exceeded."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        url = f"http://127.0.0.1:{port}/v1/timeline?limit=501"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )

        try:
            urllib.request.urlopen(req, timeout=5)
            assert False, "Expected 400 HTTPError"
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
            body = json.loads(exc.read().decode("utf-8"))
            assert body["code"] == "limit_exceeded"
    finally:
        server.stop()


def test_worker_saturation_returns_503_server_busy(tmp_path: Path) -> None:
    """When all worker semaphore slots are occupied, server returns 503 server_busy."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, max_workers=1, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True

    try:
        # Exhaust the worker semaphore
        acquired = server.acquire_worker()
        assert acquired is True

        url = f"http://127.0.0.1:{port}/v1/health"
        req = urllib.request.Request(url, method="GET")

        try:
            urllib.request.urlopen(req, timeout=5)
            assert False, "Expected 503 server_busy HTTPError"
        except urllib.error.HTTPError as exc:
            assert exc.code == 503
            body = json.loads(exc.read().decode("utf-8"))
            assert body["code"] == "server_busy"
    finally:
        server.release_worker()
        server.stop()
