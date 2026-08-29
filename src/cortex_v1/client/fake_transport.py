"""In-memory FakeTransport for socketless testing of Cortex client and TUI (§F.10).

Can be loaded with golden JSON files, dictionary fixtures, or an in-memory ApiRouter.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from cortex_v1.api.errors import problem_response
from cortex_v1.api.server import MagicMockConnection

__all__ = ["FakeTransport"]


class FakeTransport:
    """In-memory Transport protocol implementation for testing."""

    def __init__(self, router: Any | None = None) -> None:
        self.router = router
        self._responses: dict[tuple[str, str], tuple[int, dict[str, str], bytes]] = {}

    def register_response(
        self,
        method: str,
        path: str,
        *,
        status_code: int = 200,
        data: Any = None,
        json_path: Path | None = None,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Register a canned response for a (method, path) pattern."""
        key = (method.upper(), path)
        resp_headers = {"content-type": "application/json"}
        if headers:
            resp_headers.update({k.lower(): v for k, v in headers.items()})

        if json_path is not None:
            body = json_path.read_bytes()
        elif raw_body is not None:
            body = raw_body
        elif data is not None:
            body = (json.dumps(data) + "\n").encode("utf-8")
        else:
            body = b"{}\n"

        self._responses[key] = (status_code, resp_headers, body)

    def load_golden_dir(self, golden_dir: Path) -> None:
        """Load all *.json golden response files from a directory."""
        if not golden_dir.exists():
            return
        for file in golden_dir.glob("*.json"):
            # Map filename to endpoint, e.g. health.json -> /v1/health
            name = file.stem
            path = f"/v1/{name.replace('_', '/')}"
            method = "POST" if name == "explain" else "GET"
            self.register_response(method, path, json_path=file)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        """Dispatch in-memory request."""
        clean_path = urlparse(path).path
        key = (method.upper(), clean_path)

        # 1. Check registered canned responses
        if key in self._responses:
            return self._responses[key]

        # 2. Check router if available
        if self.router is not None:
            full_path = clean_path
            if params:
                import urllib.parse
                clean_params = {k: v for k, v in params.items() if v is not None}
                if clean_params:
                    full_path += "?" + urllib.parse.urlencode(clean_params)

            st, ct, b_bytes = self.router.dispatch(
                method=method.upper(),
                raw_path=full_path,
                headers=headers or {},
                body_bytes=body or b"",
                conn=MagicMockConnection(),
            )
            return st, {"content-type": ct}, b_bytes

        # 3. Default fallback 404
        st, ct, b_bytes = problem_response(404, "not_found", "Not Found", "E_NOT_FOUND", clean_path)
        return st, {"content-type": ct}, b_bytes
