"""API Limits, bounds, and saturation guard definitions (§F.9.6).

Enforces limits on header sizes, body sizes, query bounds, concurrency, and response sizes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

__all__ = ["ApiLimits"]

_MAX_HEADER_BYTES = 8192          # 8 KiB
_MAX_BODY_BYTES = 65536           # 64 KiB
_MAX_RESPONSE_BYTES = 8388608     # 8 MiB
_MAX_LIMIT_PARAM = 500
_DEFAULT_MAX_RANGE_SECONDS = 86400
_DEFAULT_MAX_WORKERS = 4
_HARD_MAX_WORKERS = 16


@dataclass(frozen=True, slots=True)
class ApiLimits:
    """Configured and enforced limits for the Cortex HTTP API (§F.9.6)."""

    MAX_HEADER_BYTES: ClassVar[int] = _MAX_HEADER_BYTES
    MAX_BODY_BYTES: ClassVar[int] = _MAX_BODY_BYTES
    MAX_RESPONSE_BYTES: ClassVar[int] = _MAX_RESPONSE_BYTES
    MAX_LIMIT_PARAM: ClassVar[int] = _MAX_LIMIT_PARAM
    DEFAULT_MAX_RANGE_SECONDS: ClassVar[int] = _DEFAULT_MAX_RANGE_SECONDS
    DEFAULT_MAX_WORKERS: ClassVar[int] = _DEFAULT_MAX_WORKERS
    HARD_MAX_WORKERS: ClassVar[int] = _HARD_MAX_WORKERS

    max_header_bytes: int = _MAX_HEADER_BYTES
    max_body_bytes: int = _MAX_BODY_BYTES
    max_response_bytes: int = _MAX_RESPONSE_BYTES
    max_limit_param: int = _MAX_LIMIT_PARAM
    max_range_seconds: int = _DEFAULT_MAX_RANGE_SECONDS
    max_workers: int = _DEFAULT_MAX_WORKERS
    request_timeout_seconds: int = 10
    read_wait_ms: int = 250
