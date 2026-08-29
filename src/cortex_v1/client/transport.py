"""Transport protocol definition for Cortex client (§F.10).
"""
from __future__ import annotations

from typing import Any, Protocol

__all__ = ["Transport"]


class Transport(Protocol):
    """Protocol for sending HTTP requests to the Cortex API."""

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        """Execute request and return (status_code, response_headers, body_bytes)."""
        ...
