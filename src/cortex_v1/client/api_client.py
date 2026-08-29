"""High-level typed client interface for Cortex HTTP API (§F.10).

Provides methods for all 13 API endpoints, unwrap logic for the standard 2xx envelope,
and typed exception handling.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, cast

from cortex_v1.client.errors import CortexApiError, CortexAuthError
from cortex_v1.client.http_transport import HttpTransport
from cortex_v1.client.transport import Transport

__all__ = ["CortexClient"]


def _format_dt(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class CortexClient:
    """Client for querying the read-only Cortex HTTP API (§F.10)."""

    def __init__(
        self,
        transport: Transport | None = None,
        base_url: str = "http://127.0.0.1:8787",
        token: str | None = None,
    ) -> None:
        self.transport: Transport = transport or HttpTransport(base_url=base_url, token=token)

    def _call(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: bytes | None = None,
    ) -> dict[str, Any]:
        """Execute request, parse JSON envelope, and return response dict."""
        status_code, headers, body_bytes = self.transport.request(
            method=method,
            path=path,
            params=params,
            body=body,
        )

        try:
            parsed = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except Exception:
            parsed = {}

        if status_code == 401:
            code = parsed.get("code", "invalid_token") if isinstance(parsed, dict) else "invalid_token"
            raise CortexAuthError(
                f"Unauthorized request to {path}: {code}",
                status_code=401,
                code=code,
                problem_detail=parsed if isinstance(parsed, dict) else {},
            )

        if status_code >= 400:
            code = parsed.get("code") if isinstance(parsed, dict) else None
            raise CortexApiError(
                f"API error ({status_code}) on {path}: {code or 'unknown'}",
                status_code=status_code,
                code=code,
                problem_detail=parsed if isinstance(parsed, dict) else {},
            )

        if not isinstance(parsed, dict):
            return {}
        return parsed

    # --- 13 Endpoints ---

    def health(self) -> dict[str, Any]:
        """GET /v1/health (Unauthenticated)."""
        resp = self._call("GET", "/v1/health")
        return cast(dict[str, Any], resp.get("data", {}))

    def capabilities(self) -> list[dict[str, Any]]:
        """GET /v1/capabilities."""
        resp = self._call("GET", "/v1/capabilities")
        data = resp.get("data", {})
        return cast(list[dict[str, Any]], data.get("capabilities", []))

    def observers(self) -> list[dict[str, Any]]:
        """GET /v1/observers."""
        resp = self._call("GET", "/v1/observers")
        data = resp.get("data", {})
        return cast(list[dict[str, Any]], data.get("observers", []))

    def system_summary(self, window_seconds: int = 900) -> dict[str, Any]:
        """GET /v1/system/summary."""
        resp = self._call("GET", "/v1/system/summary", params={"window_seconds": window_seconds})
        return cast(dict[str, Any], resp.get("data", {}))

    def processes_top(self, limit: int = 10, sort: str = "cpu") -> list[dict[str, Any]]:
        """GET /v1/processes/top."""
        resp = self._call("GET", "/v1/processes/top", params={"limit": limit, "sort": sort})
        data = resp.get("data", {})
        return cast(list[dict[str, Any]], data.get("processes", []))

    def timeline(
        self,
        from_utc: datetime | None = None,
        to_utc: datetime | None = None,
        types: list[str] | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """GET /v1/timeline."""
        params: dict[str, Any] = {
            "from": _format_dt(from_utc),
            "to": _format_dt(to_utc),
            "limit": limit,
            "cursor": cursor,
        }
        if types:
            params["types"] = ",".join(types)
        return self._call("GET", "/v1/timeline", params=params)

    def event(self, event_id: str) -> dict[str, Any]:
        """GET /v1/events/{event_id}."""
        resp = self._call("GET", f"/v1/events/{event_id}")
        return cast(dict[str, Any], resp.get("data", {}))

    def detections(
        self,
        from_utc: datetime | None = None,
        to_utc: datetime | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """GET /v1/detections."""
        params: dict[str, Any] = {
            "from": _format_dt(from_utc),
            "to": _format_dt(to_utc),
            "limit": limit,
            "cursor": cursor,
        }
        return self._call("GET", "/v1/detections", params=params)

    def episodes(
        self,
        from_utc: datetime | None = None,
        to_utc: datetime | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """GET /v1/episodes."""
        params: dict[str, Any] = {
            "from": _format_dt(from_utc),
            "to": _format_dt(to_utc),
            "limit": limit,
            "cursor": cursor,
        }
        return self._call("GET", "/v1/episodes", params=params)

    def episode(self, episode_id: str) -> dict[str, Any]:
        """GET /v1/episodes/{episode_id}."""
        resp = self._call("GET", f"/v1/episodes/{episode_id}")
        return cast(dict[str, Any], resp.get("data", {}))

    def evidence(self, reference_id: str) -> dict[str, Any]:
        """GET /v1/evidence/{reference_id}."""
        resp = self._call("GET", f"/v1/evidence/{reference_id}")
        return cast(dict[str, Any], resp.get("data", {}))

    def self_metrics(self) -> dict[str, Any]:
        """GET /v1/self."""
        resp = self._call("GET", "/v1/self")
        return cast(dict[str, Any], resp.get("data", {}))

    def explain_range(self, from_utc: datetime, to_utc: datetime) -> dict[str, Any]:
        """POST /v1/explain with range scope."""
        body = json.dumps({
            "scope": {
                "kind": "range",
                "from_utc": _format_dt(from_utc),
                "to_utc": _format_dt(to_utc),
            }
        }).encode("utf-8")
        resp = self._call("POST", "/v1/explain", body=body)
        return cast(dict[str, Any], resp.get("data", {}))

    def explain_episode(self, episode_id: str) -> dict[str, Any]:
        """POST /v1/explain with episode scope."""
        body = json.dumps({
            "scope": {
                "kind": "episode",
                "episode_id": episode_id,
            }
        }).encode("utf-8")
        resp = self._call("POST", "/v1/explain", body=body)
        return cast(dict[str, Any], resp.get("data", {}))

    def reason(
        self,
        question_kind: str,
        from_utc: str | datetime,
        to_utc: str | datetime,
    ) -> dict[str, Any]:
        """POST /v1/reason."""
        from_str = from_utc if isinstance(from_utc, str) else _format_dt(from_utc)
        to_str = to_utc if isinstance(to_utc, str) else _format_dt(to_utc)
        body = json.dumps({
            "question_kind": question_kind,
            "from": from_str,
            "to": to_str,
        }).encode("utf-8")
        resp = self._call("POST", "/v1/reason", body=body)
        return cast(dict[str, Any], resp.get("data", {}))

    def get_reason(self, request_id: str) -> dict[str, Any]:
        """GET /v1/reason/{request_id}."""
        resp = self._call("GET", f"/v1/reason/{request_id}")
        return cast(dict[str, Any], resp.get("data", {}))

    def model_status(self) -> dict[str, Any]:
        """GET /v1/model/status."""
        resp = self._call("GET", "/v1/model/status")
        return cast(dict[str, Any], resp.get("data", {}))

    def list_recommendations(
        self,
        risk_tier: str | None = None,
        fresh_only: bool = False,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """GET /v1/recommendations."""
        params: list[str] = []
        if risk_tier:
            params.append(f"risk_tier={risk_tier}")
        if fresh_only:
            params.append("fresh_only=true")
        if limit:
            params.append(f"limit={limit}")
        if cursor:
            params.append(f"cursor={cursor}")
        qs = f"?{'&'.join(params)}" if params else ""
        resp = self._call("GET", f"/v1/recommendations{qs}")
        return cast(dict[str, Any], resp.get("data", {}))

    def get_recommendation(self, recommendation_id: str) -> dict[str, Any]:
        """GET /v1/recommendations/{id}."""
        resp = self._call("GET", f"/v1/recommendations/{recommendation_id}")
        return cast(dict[str, Any], resp.get("data", {}))


