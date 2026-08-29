"""Unit tests for Cortex API 13 Endpoints, Limits, and Envelopes (§F.10).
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


def test_all_13_endpoints_reachable_and_return_valid_envelope(tmp_path: Path) -> None:
    """Verify all 13 routes return 200 with the exact §F.10.1 envelope."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        endpoints = [
            ("GET", "/v1/health", False, None),
            ("GET", "/v1/capabilities", True, None),
            ("GET", "/v1/observers", True, None),
            ("GET", "/v1/system/summary", True, None),
            ("GET", "/v1/processes/top", True, None),
            ("GET", "/v1/timeline", True, None),
            ("GET", "/v1/events/evt-1", True, None),
            ("GET", "/v1/detections", True, None),
            ("GET", "/v1/episodes", True, None),
            ("GET", "/v1/episodes/ep-1", True, None),
            ("GET", "/v1/evidence/ev-1", True, None),
            ("GET", "/v1/self", True, None),
            ("POST", "/v1/explain", True, json.dumps({"scope": {"kind": "range", "from_utc": "2026-08-28T04:00:00Z", "to_utc": "2026-08-28T04:30:00Z"}}).encode("utf-8")),
        ]

        for method, path, needs_auth, body in endpoints:
            url = f"http://127.0.0.1:{port}{path}"
            headers: dict[str, str] = {}
            if needs_auth:
                headers["Authorization"] = f"Bearer {token}"
            if body is not None:
                headers["Content-Type"] = "application/json"

            req = urllib.request.Request(url, data=body, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=5) as resp:
                assert resp.status == 200
                data = json.loads(resp.read().decode("utf-8"))

                # Strict §F.10.1 envelope validation
                assert "api_version" in data
                assert "generated_at_utc" in data
                assert "coverage" in data
                assert "data" in data
                assert "next_cursor" in data
                assert "warnings" in data
    finally:
        server.stop()


def test_evidence_endpoint_distinguishes_pruned_from_unknown(tmp_path: Path) -> None:
    """GET /v1/evidence/{id} returns resolved, pruned_by_retention, or reference_not_found."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        # 1. Resolved
        req_res = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/evidence/ev-123",
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        with urllib.request.urlopen(req_res, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))["data"]
            assert data["resolution"] == "resolved"
            assert data["record"] is not None

        # 2. Pruned by retention
        req_pruned = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/evidence/pruned-ref",
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        with urllib.request.urlopen(req_pruned, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))["data"]
            assert data["resolution"] == "unresolved"
            assert data["unresolved_reason"] == "pruned_by_retention"

        # 3. Reference not found
        req_unk = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/evidence/unknown_something",
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        with urllib.request.urlopen(req_unk, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))["data"]
            assert data["resolution"] == "unresolved"
            assert data["unresolved_reason"] == "reference_not_found"
    finally:
        server.stop()


def test_no_mutating_method_is_routed(tmp_path: Path) -> None:
    """Mutating HTTP methods (PUT, PATCH, DELETE) return 405 Method Not Allowed."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        paths = ["/v1/timeline", "/v1/health", "/v1/capabilities", "/v1/events/evt-1"]
        for p in paths:
            for bad_method in ("PUT", "DELETE", "PATCH"):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{p}",
                    headers={"Authorization": f"Bearer {token}"},
                    method=bad_method,
                )
                try:
                    urllib.request.urlopen(req, timeout=5)
                    assert False, f"Expected 405 for {bad_method} on {p}"
                except urllib.error.HTTPError as exc:
                    assert exc.code == 405
                    body = json.loads(exc.read().decode("utf-8"))
                    assert body["code"] == "method_not_allowed"
    finally:
        server.stop()


def test_explain_endpoint_rejects_free_text_and_nlp(tmp_path: Path) -> None:
    """POST /v1/explain rejects natural-language queries or extra fields with 400 unsupported_scope."""
    port = _get_free_port()
    cfg = ApiConfig(enabled=True, host="127.0.0.1", port=port, token_path="token")
    mock_engine = MagicMock()
    server = ApiServer(cfg, storage_engine=mock_engine, base_dir=tmp_path)
    assert server.start() is True
    token = server.token_manager.get_or_create_token()

    try:
        bad_payloads = [
            {"question": "Why did CPU spike?"},
            {"scope": {"kind": "range", "from_utc": "2026-08-28T04:00:00Z", "to_utc": "2026-08-28T04:30:00Z", "extra_key": "bad"}},
            {"scope": {"kind": "natural_language", "prompt": "tell me what happened"}},
            {"scope": "invalid"},
        ]

        for payload in bad_payloads:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/explain",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                urllib.request.urlopen(req, timeout=5)
                assert False, f"Expected 400 for payload {payload}"
            except urllib.error.HTTPError as exc:
                assert exc.code == 400
                body = json.loads(exc.read().decode("utf-8"))
                assert body["code"] == "unsupported_scope"
    finally:
        server.stop()
