"""Client exception hierarchy for Cortex API client (§F.10).
"""
from __future__ import annotations

from typing import Any

__all__ = [
    "CortexApiError",
    "CortexAuthError",
    "CortexClientError",
    "CortexConnectionError",
    "CortexTimeoutError",
]


class CortexClientError(Exception):
    """Base exception for all Cortex client operations."""


class CortexConnectionError(CortexClientError):
    """Raised when connection to the Cortex API server fails."""


class CortexTimeoutError(CortexClientError):
    """Raised when an API request times out."""


class CortexApiError(CortexClientError):
    """Raised when the API server returns a non-2xx error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: str | None = None,
        problem_detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.problem_detail = problem_detail or {}


class CortexAuthError(CortexApiError):
    """Raised when API token authentication fails (401 invalid_token)."""
