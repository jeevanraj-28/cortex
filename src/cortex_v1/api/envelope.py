"""API response envelope builder (§F.10.1).

Constructs the standardized 2xx response envelope with keys in the mandatory order:
api_version -> generated_at_utc -> coverage -> data -> next_cursor -> warnings.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cortex_v1.core.events.serialization import canonical_json

__all__ = ["build_api_envelope", "api_success_response"]

_API_VERSION = "1"


def build_api_envelope(
    data: Any,
    *,
    now_utc: datetime,
    coverage: dict[str, Any] | None = None,
    next_cursor: str | None = None,
    warnings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble 2xx response dictionary with keys in exact §F.10.1 order."""
    gen_iso = now_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    cov = coverage or {
        "earliest_retained_utc": None,
        "latest_retained_utc": None,
        "requested_from_utc": gen_iso,
        "requested_to_utc": gen_iso,
        "clamped": False,
        "partial": False,
    }

    return {
        "api_version": _API_VERSION,
        "generated_at_utc": gen_iso,
        "coverage": cov,
        "data": data,
        "next_cursor": next_cursor,
        "warnings": warnings or [],
    }


def api_success_response(
    data: Any,
    *,
    now_utc: datetime,
    coverage: dict[str, Any] | None = None,
    next_cursor: str | None = None,
    warnings: list[dict[str, Any]] | None = None,
    status: int = 200,
) -> tuple[int, str, bytes]:
    """Return (status, content_type, body_bytes) for a successful API response."""
    envelope = build_api_envelope(
        data=data,
        now_utc=now_utc,
        coverage=coverage,
        next_cursor=next_cursor,
        warnings=warnings,
    )
    body = (canonical_json(envelope) + "\n").encode("utf-8")
    return status, "application/json", body
