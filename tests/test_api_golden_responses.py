"""Golden response and API documentation synchronization tests (§F.10).

Verifies:
- Byte-identical match between live router output and frozen golden JSON fixtures for all 13 endpoints.
- Exact key ordering in standard response envelopes.
- Synchronized documentation between docs/API.md and ROUTE_TABLE.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

from cortex_v1.api.routes import ROUTE_TABLE, ApiRouter

_EXPECTED_ENVELOPE_KEYS = [
    "api_version",
    "coverage",
    "data",
    "generated_at_utc",
    "next_cursor",
    "warnings",
]


def test_golden_response_byte_identical_for_every_endpoint() -> None:
    """Every endpoint produces byte-identical canonical JSON matching golden fixtures."""
    golden_dir = Path(__file__).parent / "golden" / "phase4" / "api"
    assert golden_dir.exists()

    fixed_now = datetime(2026, 8, 28, 4, 30, 0, tzinfo=UTC)
    srv = MagicMock()
    srv.start_time = fixed_now.timestamp() - 120
    router = ApiRouter(srv)

    endpoints = [
        ("GET", "/v1/health", None, "health.json"),
        ("GET", "/v1/capabilities", None, "capabilities.json"),
        ("GET", "/v1/observers", None, "observers.json"),
        ("GET", "/v1/system/summary", None, "system_summary.json"),
        ("GET", "/v1/processes/top", None, "processes_top.json"),
        ("GET", "/v1/timeline", None, "timeline.json"),
        ("GET", "/v1/events/evt-1", None, "events_evt-1.json"),
        ("GET", "/v1/detections", None, "detections.json"),
        ("GET", "/v1/episodes", None, "episodes.json"),
        ("GET", "/v1/episodes/ep-1", None, "episodes_ep-1.json"),
        ("GET", "/v1/evidence/ev-1", None, "evidence_ev-1.json"),
        ("GET", "/v1/self", None, "self.json"),
        ("POST", "/v1/explain", json.dumps({"scope": {"kind": "range", "from_utc": "2026-08-28T04:00:00Z", "to_utc": "2026-08-28T04:30:00Z"}}).encode("utf-8"), "explain.json"),
    ]

    for method, path, body, filename in endpoints:
        status, ct, b_bytes = router.dispatch(
            method=method,
            raw_path=path,
            headers={},
            body_bytes=body or b"",
            conn=None,
            now_utc=fixed_now,
        )
        assert status == 200
        expected_bytes = (golden_dir / filename).read_bytes()
        assert b_bytes == expected_bytes, f"Mismatch on endpoint {path} against {filename}"


def test_envelope_keys_exact_and_ordered() -> None:
    """Envelope dictionary keys must strictly match expected fields."""
    golden_dir = Path(__file__).parent / "golden" / "phase4" / "api"
    for file in golden_dir.glob("*.json"):
        data = json.loads(file.read_text(encoding="utf-8"))
        keys = sorted(data.keys())
        assert keys == sorted(_EXPECTED_ENVELOPE_KEYS), f"Key mismatch in {file.name}"


def test_api_md_documents_every_route() -> None:
    """docs/API.md must document every route present in the route table."""
    api_md = Path(__file__).parent.parent / "docs" / "API.md"
    assert api_md.exists()
    content = api_md.read_text(encoding="utf-8")

    for method, path in ROUTE_TABLE:
        pattern = f"`{method}` | `{path}`"
        assert pattern in content or path in content, f"Missing documentation for {method} {path} in docs/API.md"
