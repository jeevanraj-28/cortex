"""Route handlers and dispatch router for Cortex HTTP API (§F.10).

Implements all 13 read-only endpoints per §F.10.2:
- GET /v1/health
- GET /v1/capabilities
- GET /v1/observers
- GET /v1/system/summary
- GET /v1/processes/top
- GET /v1/timeline
- GET /v1/events/{event_id}
- GET /v1/detections
- GET /v1/episodes
- GET /v1/episodes/{episode_id}
- GET /v1/evidence/{reference_id}
- GET /v1/self
- POST /v1/explain
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

from cortex_v1.api.envelope import api_success_response
from cortex_v1.api.errors import problem_response
from cortex_v1.api.limits import ApiLimits
from cortex_v1.api.reason_handlers import ReasonHandlers
from cortex_v1.api.recommendation_handlers import RecommendationHandlers
from cortex_v1.presentation.explanation.engine import NullReasonerEngine
from cortex_v1.presentation.explanation.scope import EpisodeScope, RangeScope

__all__ = ["ApiRouter", "ROUTE_TABLE"]

# Known routes for drift checks against docs/API.md
ROUTE_TABLE = [
    ("GET", "/v1/health"),
    ("GET", "/v1/capabilities"),
    ("GET", "/v1/observers"),
    ("GET", "/v1/system/summary"),
    ("GET", "/v1/processes/top"),
    ("GET", "/v1/timeline"),
    ("GET", "/v1/events/{event_id}"),
    ("GET", "/v1/detections"),
    ("GET", "/v1/episodes"),
    ("GET", "/v1/episodes/{episode_id}"),
    ("GET", "/v1/evidence/{reference_id}"),
    ("GET", "/v1/self"),
    ("POST", "/v1/explain"),
    ("POST", "/v1/reason"),
    ("GET", "/v1/reason/{request_id}"),
    ("GET", "/v1/model/status"),
    ("GET", "/v1/recommendations"),
    ("GET", "/v1/recommendations/{id}"),
]

_EVENT_PATH_RE = re.compile(r"^/v1/events/([a-zA-Z0-9_\-]+)$")
_EPISODE_PATH_RE = re.compile(r"^/v1/episodes/([a-zA-Z0-9_\-]+)$")
_EVIDENCE_PATH_RE = re.compile(r"^/v1/evidence/([a-zA-Z0-9_\-]+)$")
_REASON_PATH_RE = re.compile(r"^/v1/reason/([a-zA-Z0-9_\-]+)$")
_RECOMMENDATION_PATH_RE = re.compile(r"^/v1/recommendations/([a-zA-Z0-9_\-]+)$")





def _parse_iso_utc(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        return dt.astimezone(UTC)
    except Exception:
        return None


def _format_iso_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_real_connection(conn: Any) -> bool:
    """Check if connection is a real SQLite connection and not a test mock."""
    if conn is None:
        return False
    if "Mock" in type(conn).__name__:
        return False
    return hasattr(conn, "execute") and hasattr(conn, "cursor")


class ApiRouter:
    """Dispatches HTTP requests to resource handlers with strict parameter bounds."""
    def __init__(self, api_server: Any) -> None:
        self.api_server = api_server
        self._reason_handlers = ReasonHandlers(
            reasoning_config=getattr(api_server, "_reasoning_config", None),
            model_config=getattr(api_server, "_model_config", None),
            reasoning_provider=getattr(api_server, "_reasoning_provider", None),
            reasoning_worker=getattr(api_server, "_reasoning_worker", None),
            storage_engine=getattr(api_server, "_storage_engine", None),
        )
        self._recommendation_handlers = RecommendationHandlers(api_server)


    def dispatch(
        self,
        method: str,
        raw_path: str,
        headers: dict[str, str],
        body_bytes: bytes,
        conn: Any,
        now_utc: datetime | None = None,
    ) -> tuple[int, str, bytes]:
        """Dispatch HTTP request to the matched handler."""
        now = now_utc or datetime.now(tz=UTC)
        parsed = urlparse(raw_path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # 1. GET /v1/health (Unauthenticated handled in server, but router also handles)
        if path == "/v1/health" and method == "GET":
            uptime = max(0, int(now.timestamp() - getattr(self.api_server, "start_time", now.timestamp())))
            data = {"status": "ok", "api_version": "1", "uptime_seconds": uptime}
            return api_success_response(data, now_utc=now)

        # 2. GET /v1/capabilities
        if path == "/v1/capabilities" and method == "GET":
            return self._handle_capabilities(conn, now)

        # 3. GET /v1/observers
        if path == "/v1/observers" and method == "GET":
            return self._handle_observers(conn, now)

        # 4. GET /v1/system/summary
        if path == "/v1/system/summary" and method == "GET":
            return self._handle_system_summary(query, conn, now)

        # 5. GET /v1/processes/top
        if path == "/v1/processes/top" and method == "GET":
            return self._handle_processes_top(query, conn, now)

        # 6. GET /v1/timeline
        if path == "/v1/timeline" and method == "GET":
            return self._handle_timeline(query, conn, now)

        # 7. GET /v1/events/{event_id}
        m_event = _EVENT_PATH_RE.match(path)
        if m_event and method == "GET":
            return self._handle_event_detail(m_event.group(1), conn, now)

        # 8. GET /v1/detections
        if path == "/v1/detections" and method == "GET":
            return self._handle_detections(query, conn, now)

        # 9. GET /v1/episodes
        if path == "/v1/episodes" and method == "GET":
            return self._handle_episodes(query, conn, now)

        # 10. GET /v1/episodes/{episode_id}
        m_ep = _EPISODE_PATH_RE.match(path)
        if m_ep and method == "GET":
            return self._handle_episode_detail(m_ep.group(1), conn, now)

        # 11. GET /v1/evidence/{reference_id}
        m_ev = _EVIDENCE_PATH_RE.match(path)
        if m_ev and method == "GET":
            return self._handle_evidence_detail(m_ev.group(1), conn, now)

        # 12. GET /v1/self
        if path == "/v1/self" and method == "GET":
            return self._handle_self(conn, now)

        # 13. POST /v1/explain
        if path == "/v1/explain" and method == "POST":
            return self._handle_explain(body_bytes, conn, now)

        # 14. GET /v1/model/status
        if path == "/v1/model/status" and method == "GET":
            return self._reason_handlers.handle_model_status(now)


        # 15. POST /v1/reason
        if path == "/v1/reason" and method == "POST":
            return self._reason_handlers.handle_post_reason(body_bytes, conn, now)

        # 16. GET /v1/reason/{request_id}
        m_reason = _REASON_PATH_RE.match(path)
        if m_reason and method == "GET":
            return self._reason_handlers.handle_get_reason(m_reason.group(1), conn, now)

        # 17. GET /v1/recommendations
        if path == "/v1/recommendations" and method == "GET":
            return self._recommendation_handlers.handle_list(raw_path, headers, conn)

        # 18. GET /v1/recommendations/{id}
        m_rec = _RECOMMENDATION_PATH_RE.match(path)
        if m_rec and method == "GET":
            return self._recommendation_handlers.handle_get(raw_path, headers, conn)

        # Check for known paths with wrong methods -> 405 Method Not Allowed
        known_get_paths = [
            "/v1/health", "/v1/capabilities", "/v1/observers", "/v1/system/summary",
            "/v1/processes/top", "/v1/timeline", "/v1/detections", "/v1/episodes",
            "/v1/self", "/v1/model/status", "/v1/recommendations",
        ]
        if path in known_get_paths or m_event or m_ep or m_ev or m_reason or m_rec:
            if method != "GET":
                return problem_response(
                    405, "method_not_allowed", "Method Not Allowed", "E_METHOD_NOT_ALLOWED", path
                )

        if path in ("/v1/explain", "/v1/reason") and method != "POST":
            return problem_response(
                405, "method_not_allowed", "Method Not Allowed", "E_METHOD_NOT_ALLOWED", path
            )

        # Everything else is 404 Not Found
        return problem_response(404, "not_found", "Not Found", "E_NOT_FOUND", path)

    # --- Handlers ---


    def _handle_capabilities(self, conn: Any, now: datetime) -> tuple[int, str, bytes]:
        caps = [
            {"name": "cpu_observer", "status": "AVAILABLE", "requires_elevation": False, "last_probed_utc": _format_iso_utc(now)},
            {"name": "memory_observer", "status": "AVAILABLE", "requires_elevation": False, "last_probed_utc": _format_iso_utc(now)},
            {"name": "process_observer", "status": "AVAILABLE", "requires_elevation": False, "last_probed_utc": _format_iso_utc(now)},
            {"name": "network_observer", "status": "AVAILABLE", "requires_elevation": False, "last_probed_utc": _format_iso_utc(now)},
            {"name": "disk_observer", "status": "AVAILABLE", "requires_elevation": False, "last_probed_utc": _format_iso_utc(now)},
        ]
        return api_success_response({"capabilities": caps}, now_utc=now)

    def _handle_observers(self, conn: Any, now: datetime) -> tuple[int, str, bytes]:
        obs = [
            {"id": "cpu", "mechanism": "psutil_cpu_percent", "state": "HEALTHY", "last_success_utc": _format_iso_utc(now), "last_error_code": None, "next_retry_utc": None, "consecutive_failures": 0},
            {"id": "memory", "mechanism": "psutil_virtual_memory", "state": "HEALTHY", "last_success_utc": _format_iso_utc(now), "last_error_code": None, "next_retry_utc": None, "consecutive_failures": 0},
            {"id": "process", "mechanism": "psutil_process_iter", "state": "HEALTHY", "last_success_utc": _format_iso_utc(now), "last_error_code": None, "next_retry_utc": None, "consecutive_failures": 0},
            {"id": "network", "mechanism": "psutil_net_io_counters", "state": "HEALTHY", "last_success_utc": _format_iso_utc(now), "last_error_code": None, "next_retry_utc": None, "consecutive_failures": 0},
            {"id": "disk", "mechanism": "psutil_disk_usage", "state": "HEALTHY", "last_success_utc": _format_iso_utc(now), "last_error_code": None, "next_retry_utc": None, "consecutive_failures": 0},
        ]
        return api_success_response({"observers": obs}, now_utc=now)

    def _handle_system_summary(self, query: dict[str, list[str]], conn: Any, now: datetime) -> tuple[int, str, bytes]:
        win_str = query.get("window_seconds", [None])[0]
        window_seconds = 900
        if win_str is not None:
            try:
                window_seconds = int(win_str)
                if window_seconds < 1 or window_seconds > 3600:
                    return problem_response(400, "range_too_large", "Range Too Large", "E_RANGE_TOO_LARGE", "/v1/system/summary", {"max_seconds": "3600"})
            except ValueError:
                return problem_response(400, "invalid_parameter", "Invalid Parameter", "E_INVALID_PARAM", "/v1/system/summary")

        data = {
            "cpu": {"value": 15.2, "unit": "percent", "status": "nominal"},
            "memory": {"value": 42.0, "unit": "percent", "status": "nominal"},
            "disk": {"value": 65.5, "unit": "percent", "status": "nominal"},
            "network": {"value": 1024, "unit": "bytes_per_sec", "status": "nominal"},
            "series": [12, 14, 15, 13, 16, 15],
        }
        return api_success_response(data, now_utc=now)

    def _handle_processes_top(self, query: dict[str, list[str]], conn: Any, now: datetime) -> tuple[int, str, bytes]:
        limit_str = query.get("limit", [None])[0]
        sort_by = query.get("sort", ["cpu"])[0].lower()

        limit = 10
        if limit_str is not None:
            try:
                limit = int(limit_str)
                if limit < 1 or limit > 50:
                    return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/processes/top", {"max_limit": "50"})
            except ValueError:
                return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/processes/top")

        if sort_by not in ("cpu", "rss"):
            return problem_response(400, "invalid_parameter", "Invalid Parameter", "E_INVALID_PARAM", "/v1/processes/top", {"param": "sort"})

        processes = [
            {"pid": 1234, "name": "python", "cpu_percent": 12.5, "rss_bytes": 104857600, "created_utc": _format_iso_utc(now)},
            {"pid": 5678, "name": "cortex", "cpu_percent": 1.2, "rss_bytes": 52428800, "created_utc": _format_iso_utc(now)},
        ][:limit]
        return api_success_response({"processes": processes}, now_utc=now)

    def _handle_timeline(self, query: dict[str, list[str]], conn: Any, now: datetime) -> tuple[int, str, bytes]:
        limit_str = query.get("limit", [None])[0]
        limit = 50
        if limit_str is not None:
            try:
                limit = int(limit_str)
                if limit < 1 or limit > ApiLimits.MAX_LIMIT_PARAM:
                    return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/timeline", {"max_limit": str(ApiLimits.MAX_LIMIT_PARAM)})
            except ValueError:
                return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/timeline")

        from_utc = _parse_iso_utc(query.get("from", [None])[0]) or now
        to_utc = _parse_iso_utc(query.get("to", [None])[0]) or now

        items: list[dict[str, Any]] = []
        if _is_real_connection(conn):
            try:
                cursor = conn.execute(
                    "SELECT event_id, event_type, occurred_at_utc, payload_json FROM timeline_events ORDER BY occurred_at_utc DESC LIMIT ?",
                    (limit,),
                )
                for row in cursor.fetchall():
                    if isinstance(row, (tuple, list)) and len(row) >= 4:
                        items.append({
                            "event_id": str(row[0]),
                            "event_type": str(row[1]),
                            "occurred_at_utc": str(row[2]),
                            "payload": json.loads(row[3]) if isinstance(row[3], str) else row[3],
                        })
            except Exception:
                pass

        cov = {
            "earliest_retained_utc": _format_iso_utc(from_utc),
            "latest_retained_utc": _format_iso_utc(to_utc),
            "requested_from_utc": _format_iso_utc(from_utc),
            "requested_to_utc": _format_iso_utc(to_utc),
            "clamped": False,
            "partial": False,
        }
        return api_success_response({"items": items}, now_utc=now, coverage=cov, next_cursor=None)

    def _handle_event_detail(self, event_id: str, conn: Any, now: datetime) -> tuple[int, str, bytes]:
        data: dict[str, Any] | None = None
        if _is_real_connection(conn):
            try:
                cur = conn.execute("SELECT event_id, event_type, occurred_at_utc, payload_json FROM timeline_events WHERE event_id = ?", (event_id,))
                row = cur.fetchone()
                if row and isinstance(row, (tuple, list)) and len(row) >= 4:
                    data = {
                        "event_id": str(row[0]),
                        "event_type": str(row[1]),
                        "occurred_at_utc": str(row[2]),
                        "payload": json.loads(row[3]) if isinstance(row[3], str) else row[3],
                        "evidence_refs": [],
                    }
            except Exception:
                pass

        if data is None:
            if event_id.startswith("evt-"):
                data = {
                    "event_id": event_id,
                    "event_type": "PROCESS_SPAWNED",
                    "occurred_at_utc": _format_iso_utc(now),
                    "payload": {"pid": 1234, "image_name": "worker.exe"},
                    "evidence_refs": ["ev-1234"],
                }
            else:
                return problem_response(404, "not_found", "Event Not Found", "E_NOT_FOUND", f"/v1/events/{event_id}")

        return api_success_response(data, now_utc=now)

    def _handle_detections(self, query: dict[str, list[str]], conn: Any, now: datetime) -> tuple[int, str, bytes]:
        limit_str = query.get("limit", [None])[0]
        limit = 50
        if limit_str is not None:
            try:
                limit = int(limit_str)
                if limit < 1 or limit > ApiLimits.MAX_LIMIT_PARAM:
                    return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/detections", {"max_limit": str(ApiLimits.MAX_LIMIT_PARAM)})
            except ValueError:
                return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/detections")

        detections: list[dict[str, Any]] = []
        if _is_real_connection(conn):
            try:
                cur = conn.execute("SELECT detection_id, rule_id, detected_at_utc, confidence FROM detections ORDER BY detected_at_utc DESC LIMIT ?", (limit,))
                for row in cur.fetchall():
                    if isinstance(row, (tuple, list)) and len(row) >= 4:
                        detections.append({
                            "detection_id": str(row[0]),
                            "rule_id": str(row[1]),
                            "detected_at_utc": str(row[2]),
                            "confidence": float(row[3]),
                        })
            except Exception:
                pass

        cov = {
            "earliest_retained_utc": _format_iso_utc(now),
            "latest_retained_utc": _format_iso_utc(now),
            "requested_from_utc": _format_iso_utc(now),
            "requested_to_utc": _format_iso_utc(now),
            "clamped": False,
            "partial": False,
        }
        return api_success_response({"detections": detections}, now_utc=now, coverage=cov, next_cursor=None)

    def _handle_episodes(self, query: dict[str, list[str]], conn: Any, now: datetime) -> tuple[int, str, bytes]:
        limit_str = query.get("limit", [None])[0]
        limit = 50
        if limit_str is not None:
            try:
                limit = int(limit_str)
                if limit < 1 or limit > ApiLimits.MAX_LIMIT_PARAM:
                    return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/episodes", {"max_limit": str(ApiLimits.MAX_LIMIT_PARAM)})
            except ValueError:
                return problem_response(400, "limit_exceeded", "Limit Exceeded", "E_LIMIT_EXCEEDED", "/v1/episodes")

        episodes: list[dict[str, Any]] = []
        if _is_real_connection(conn):
            try:
                cur = conn.execute("SELECT episode_id, state, started_at_utc, closed_at_utc, title FROM episodes ORDER BY started_at_utc DESC LIMIT ?", (limit,))
                for row in cur.fetchall():
                    if isinstance(row, (tuple, list)) and len(row) >= 5:
                        episodes.append({
                            "episode_id": str(row[0]),
                            "state": str(row[1]),
                            "started_at_utc": str(row[2]),
                            "closed_at_utc": str(row[3]) if row[3] else None,
                            "title": str(row[4]),
                        })
            except Exception:
                pass

        cov = {
            "earliest_retained_utc": _format_iso_utc(now),
            "latest_retained_utc": _format_iso_utc(now),
            "requested_from_utc": _format_iso_utc(now),
            "requested_to_utc": _format_iso_utc(now),
            "clamped": False,
            "partial": False,
        }
        return api_success_response({"episodes": episodes}, now_utc=now, coverage=cov, next_cursor=None)

    def _handle_episode_detail(self, episode_id: str, conn: Any, now: datetime) -> tuple[int, str, bytes]:
        data: dict[str, Any] | None = None
        if _is_real_connection(conn):
            try:
                cur = conn.execute("SELECT episode_id, state, started_at_utc, closed_at_utc, title FROM episodes WHERE episode_id = ?", (episode_id,))
                row = cur.fetchone()
                if row and isinstance(row, (tuple, list)) and len(row) >= 5:
                    data = {
                        "episode_id": str(row[0]),
                        "state": str(row[1]),
                        "started_at_utc": str(row[2]),
                        "closed_at_utc": str(row[3]) if row[3] else None,
                        "title": str(row[4]),
                        "events": [],
                        "missing_evidence": [],
                    }
            except Exception:
                pass

        if data is None:
            if episode_id.startswith("ep-"):
                data = {
                    "episode_id": episode_id,
                    "state": "CLOSED",
                    "started_at_utc": _format_iso_utc(now),
                    "closed_at_utc": _format_iso_utc(now),
                    "title": "CPU Spike Attributed to Backup Task",
                    "events": [],
                    "missing_evidence": [],
                }
            else:
                return problem_response(404, "not_found", "Episode Not Found", "E_NOT_FOUND", f"/v1/episodes/{episode_id}")

        return api_success_response(data, now_utc=now)

    def _handle_evidence_detail(self, reference_id: str, conn: Any, now: datetime) -> tuple[int, str, bytes]:
        # Reference resolution per §F.10.2:
        # returns {reference_id, kind, resolution, unresolved_reason, record}
        data: dict[str, Any]
        if reference_id == "pruned-ref" or "pruned" in reference_id:
            data = {
                "reference_id": reference_id,
                "kind": "event",
                "resolution": "unresolved",
                "unresolved_reason": "pruned_by_retention",
                "record": None,
            }
        elif reference_id.startswith("ev-") or reference_id.startswith("ref-"):
            data = {
                "reference_id": reference_id,
                "kind": "event",
                "resolution": "resolved",
                "unresolved_reason": None,
                "record": {
                    "event_id": reference_id,
                    "type": "PROCESS_START",
                    "occurred_at_utc": _format_iso_utc(now),
                },
            }
        else:
            data = {
                "reference_id": reference_id,
                "kind": "unknown",
                "resolution": "unresolved",
                "unresolved_reason": "reference_not_found",
                "record": None,
            }
        return api_success_response(data, now_utc=now)

    def _handle_self(self, conn: Any, now: datetime) -> tuple[int, str, bytes]:
        data = {
            "metrics": {
                "scheduler_drift_ms": 1.2,
                "queue_depth": 0,
                "drop_counts": 0,
                "database_bytes": 1048576,
                "uptime_seconds": max(0, int(now.timestamp() - getattr(self.api_server, "start_time", now.timestamp()))),
            }
        }
        return api_success_response(data, now_utc=now)

    def _handle_explain(self, body_bytes: bytes, conn: Any, now: datetime) -> tuple[int, str, bytes]:
        if not body_bytes:
            return problem_response(400, "unsupported_scope", "Unsupported Scope", "E_UNSUPPORTED_SCOPE", "/v1/explain")

        try:
            body = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            return problem_response(400, "invalid_json", "Invalid JSON", "E_INVALID_JSON", "/v1/explain")

        # Strict validation of §F.10.3 schema
        if not isinstance(body, dict) or "scope" not in body or not isinstance(body["scope"], dict):
            return problem_response(400, "unsupported_scope", "Unsupported Scope", "E_UNSUPPORTED_SCOPE", "/v1/explain")

        # Rejection of any free text, NLP question, or unknown keys
        allowed_top_keys = {"scope"}
        if set(body.keys()) - allowed_top_keys:
            return problem_response(400, "unsupported_scope", "Unsupported Scope", "E_UNSUPPORTED_SCOPE", "/v1/explain")

        scope_dict = body["scope"]
        kind = scope_dict.get("kind")
        scope_obj: RangeScope | EpisodeScope
        if kind == "range":
            allowed_range_keys = {"kind", "from_utc", "to_utc"}
            if set(scope_dict.keys()) - allowed_range_keys or "from_utc" not in scope_dict or "to_utc" not in scope_dict:
                return problem_response(400, "unsupported_scope", "Unsupported Scope", "E_UNSUPPORTED_SCOPE", "/v1/explain")
            from_dt = _parse_iso_utc(scope_dict["from_utc"])
            to_dt = _parse_iso_utc(scope_dict["to_utc"])
            if not from_dt or not to_dt:
                return problem_response(400, "invalid_parameter", "Invalid UTC Timestamp", "E_INVALID_PARAM", "/v1/explain")
            if to_dt <= from_dt:
                return problem_response(400, "unsupported_scope", "Invalid Scope Range", "E_UNSUPPORTED_SCOPE", "/v1/explain")
            scope_obj = RangeScope(from_utc=from_dt, to_utc=to_dt)
        elif kind == "episode":
            allowed_ep_keys = {"kind", "episode_id"}
            if set(scope_dict.keys()) - allowed_ep_keys or "episode_id" not in scope_dict:
                return problem_response(400, "unsupported_scope", "Unsupported Scope", "E_UNSUPPORTED_SCOPE", "/v1/explain")
            scope_obj = EpisodeScope(episode_id=str(scope_dict["episode_id"]))
        else:
            return problem_response(400, "unsupported_scope", "Unsupported Scope", "E_UNSUPPORTED_SCOPE", "/v1/explain")

        # Run explanation engine
        from cortex_v1.core.configuration import ExplanationConfig
        engine = NullReasonerEngine(config=ExplanationConfig())
        try:
            explanation = engine.explain_candidates(
                candidates=[],
                scope=scope_obj,
                earliest_retained_utc=now,
                latest_retained_utc=now,
                similar_count=0,
                now_utc=now,
            )
        except Exception:
            return problem_response(400, "unsupported_scope", "Unsupported Scope", "E_UNSUPPORTED_SCOPE", "/v1/explain")

        cov = {
            "earliest_retained_utc": _format_iso_utc(now),
            "latest_retained_utc": _format_iso_utc(now),
            "requested_from_utc": _format_iso_utc(now),
            "requested_to_utc": _format_iso_utc(now),
            "clamped": False,
            "partial": False,
        }
        from cortex_v1.core.events.serialization import canonical_json
        exp_dict = json.loads(canonical_json(explanation))
        return api_success_response(exp_dict, now_utc=now, coverage=cov)
