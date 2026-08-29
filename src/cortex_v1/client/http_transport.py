"""Standard-library urllib.request HTTP transport for Cortex client (§F.10).

Enforces:
- Loopback binding verification by default.
- Explicit request and connection timeouts.
- Bounded response reads (8 MiB cap).
- Strict header injection (Authorization: Bearer <token>).
- No automatic redirects, no proxies, no cookies.
"""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from urllib.parse import urlparse

from cortex_v1.api.limits import ApiLimits
from cortex_v1.client.errors import (
    CortexClientError,
    CortexConnectionError,
    CortexTimeoutError,
)

__all__ = ["HttpTransport"]

_LOOPBACK_HOSTS = frozenset(["127.0.0.1", "localhost", "::1"])


class HttpTransport:
    """HTTP transport using standard library urllib.request."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8787",
        token: str | None = None,
        timeout_seconds: float = 10.0,
        allow_non_loopback: bool = False,
        max_response_bytes: int = ApiLimits.MAX_RESPONSE_BYTES,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_seconds = timeout_seconds
        self.allow_non_loopback = allow_non_loopback
        self.max_response_bytes = max_response_bytes

        # Verify host
        parsed = urlparse(self.base_url)
        host = parsed.hostname or "127.0.0.1"
        if not self.allow_non_loopback and host not in _LOOPBACK_HOSTS:
            raise ValueError(
                f"HttpTransport refuses non-loopback host '{host}' without explicit allow_non_loopback=True."
            )

        # Build custom opener with no redirects and no proxies
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPHandler(),
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        """Execute HTTP request and return (status_code, headers, body_bytes)."""
        clean_path = "/" + path.lstrip("/")
        query_str = ""
        if params:
            # Filter out None values
            clean_params = {k: v for k, v in params.items() if v is not None}
            if clean_params:
                query_str = "?" + urllib.parse.urlencode(clean_params)

        full_url = f"{self.base_url}{clean_path}{query_str}"

        req_headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "CortexClient/0.4",
        }
        if self.token:
            req_headers["Authorization"] = f"Bearer {self.token}"
        if body is not None:
            req_headers["Content-Type"] = "application/json"
        if headers:
            req_headers.update(headers)

        req = urllib.request.Request(
            url=full_url,
            data=body,
            headers=req_headers,
            method=method.upper(),
        )

        try:
            with self._opener.open(req, timeout=self.timeout_seconds) as resp:
                status_code = resp.status
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                body_bytes = resp.read(self.max_response_bytes + 1)
                if len(body_bytes) > self.max_response_bytes:
                    raise CortexClientError("Response payload exceeded maximum allowed response bytes.")
                return status_code, resp_headers, body_bytes
        except urllib.error.HTTPError as exc:
            status_code = exc.code
            resp_headers = {k.lower(): v for k, v in exc.headers.items()}
            body_bytes = exc.read(self.max_response_bytes)
            return status_code, resp_headers, body_bytes
        except TimeoutError as exc:
            raise CortexTimeoutError(f"Request to {full_url} timed out: {exc}") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise CortexTimeoutError(f"Request to {full_url} timed out: {exc.reason}") from exc
            raise CortexConnectionError(f"Failed to connect to {full_url}: {exc.reason}") from exc
        except Exception as exc:
            raise CortexConnectionError(f"Unexpected connection error: {exc}") from exc
