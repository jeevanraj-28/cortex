"""Deterministic Evidence Export Bundle builder (§F.8).

Produces self-contained, redacted, checksum-verified evidence directories
suitable for external transfer and forensics.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.presentation.contracts import Explanation
from cortex_v1.presentation.export.redaction import Redactor, format_csv_row

__all__ = ["ExportBundleBuilder", "BundlePartInfo", "ExportManifest"]

_TOOL_VERSION = "0.4.0"
_BUNDLE_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class BundlePartInfo:
    name: str
    bytes: int
    sha256: str
    lines: int


@dataclass(frozen=True, slots=True)
class ExportManifest:
    bundle_schema_version: int
    tool_version: str
    generated_at_utc: str
    scope: dict[str, Any]
    retained_window: dict[str, str | None]
    redaction: dict[str, str]
    counts: dict[str, int]
    parts: tuple[BundlePartInfo, ...]
    warnings: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_schema_version": self.bundle_schema_version,
            "tool_version": self.tool_version,
            "generated_at_utc": self.generated_at_utc,
            "scope": self.scope,
            "retained_window": self.retained_window,
            "redaction": self.redaction,
            "counts": self.counts,
            "parts": [
                {
                    "name": p.name,
                    "bytes": p.bytes,
                    "sha256": p.sha256,
                    "lines": p.lines,
                }
                for p in self.parts
            ],
            "warnings": self.warnings,
        }


class ExportBundleBuilder:
    """Builds a deterministic export directory from stored evidence (§F.8)."""

    def __init__(
        self,
        db_path: Path,
        redactor: Redactor | None = None,
        include_command_lines: bool = False,
    ) -> None:
        self._db_path = db_path
        self._redactor = redactor or Redactor()
        self._include_command_lines = include_command_lines

    def build_bundle(
        self,
        out_dir: Path,
        *,
        from_utc: datetime,
        to_utc: datetime,
        now_utc: datetime,
        explanation: Explanation | None = None,
        app: Any = None,
        export_format: str = "ndjson",
    ) -> ExportManifest:
        """Write the §F.8 export bundle to out_dir and return its manifest."""
        out_dir.mkdir(parents=True, exist_ok=True)
        from_iso = from_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        to_iso = to_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        gen_iso = now_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        parts: list[BundlePartInfo] = []
        counts: dict[str, int] = {
            "events": 0,
            "detections": 0,
            "episodes": 0,
            "observations": 0,
            "truncated": 0,
        }
        warnings: list[dict[str, Any]] = []

        earliest_retained_utc: str | None = None
        latest_retained_utc: str | None = None

        if self._db_path.exists():
            conn = sqlite3.connect(f"file:{self._db_path.as_posix()}?mode=ro", uri=True)
            # Find retained window
            row = conn.execute("SELECT MIN(occurred_at_utc), MAX(occurred_at_utc) FROM events;").fetchone()
            if row and row[0]:
                earliest_retained_utc = row[0]
                latest_retained_utc = row[1]

            # 1. explanation.json (if present)
            if explanation is not None:
                exp_dict = json.loads(canonical_json(explanation))
                exp_bytes = (canonical_json(exp_dict) + "\n").encode("utf-8")
                part = self._write_part_bytes(out_dir, "explanation.json", exp_bytes, lines=1)
                parts.append(part)

            # 2. events.ndjson
            event_rows = conn.execute(
                "SELECT event_id, event_type, schema_version, lane, occurred_at_utc, "
                "observed_at_utc, actor_identity, actor_display_name, payload_json "
                "FROM events WHERE occurred_at_utc >= ? AND occurred_at_utc <= ? "
                "ORDER BY occurred_at_utc ASC, event_id ASC;",
                (from_iso, to_iso),
            ).fetchall()
            counts["events"] = len(event_rows)

            event_lines: list[str] = []
            for r in event_rows:
                raw_payload = json.loads(r[8]) if r[8] else {}
                redacted_payload = self._redact_event_payload(raw_payload)
                evt_dict = {
                    "event_id": r[0],
                    "event_type": r[1],
                    "schema_version": r[2],
                    "lane": r[3],
                    "occurred_at_utc": r[4],
                    "observed_at_utc": r[5],
                    "actor_identity": self._redact_actor_identity(r[6]),
                    "actor_display_name": self._redact_path(r[7]),
                    "payload": redacted_payload,
                }
                event_lines.append(canonical_json(evt_dict))

            events_bytes = ("\n".join(event_lines) + ("\n" if event_lines else "")).encode("utf-8")
            parts.append(self._write_part_bytes(out_dir, "events.ndjson", events_bytes, lines=len(event_lines)))

            # 3. detections.ndjson
            det_rows = conn.execute(
                "SELECT detection_id, rule_id, scope_key, severity, confidence, "
                "detected_at_utc, summary, recurrence_count, context_json "
                "FROM detections WHERE detected_at_utc >= ? AND detected_at_utc <= ? "
                "ORDER BY detected_at_utc ASC, detection_id ASC;",
                (from_iso, to_iso),
            ).fetchall()
            counts["detections"] = len(det_rows)

            det_lines: list[str] = []
            for r in det_rows:
                ctx_data = json.loads(r[8]) if r[8] else {}
                det_dict = {
                    "detection_id": r[0],
                    "rule_id": r[1],
                    "scope_key": r[2],
                    "severity": r[3],
                    "confidence": r[4],
                    "detected_at_utc": r[5],
                    "summary": r[6],
                    "recurrence_count": r[7],
                    "context": ctx_data,
                }
                det_lines.append(canonical_json(det_dict))

            det_bytes = ("\n".join(det_lines) + ("\n" if det_lines else "")).encode("utf-8")
            parts.append(self._write_part_bytes(out_dir, "detections.ndjson", det_bytes, lines=len(det_lines)))

            # 4. episodes.ndjson
            ep_rows = conn.execute(
                "SELECT episode_id, state, opened_at_utc, closed_at_utc, completeness, "
                "close_reason, summary, event_count, detection_count "
                "FROM episodes WHERE opened_at_utc >= ? AND opened_at_utc <= ? "
                "ORDER BY opened_at_utc ASC, episode_id ASC;",
                (from_iso, to_iso),
            ).fetchall()
            counts["episodes"] = len(ep_rows)

            ep_lines: list[str] = []
            for r in ep_rows:
                ep_dict = {
                    "episode_id": r[0],
                    "state": r[1],
                    "opened_at_utc": r[2],
                    "closed_at_utc": r[3],
                    "completeness": r[4],
                    "close_reason": r[5],
                    "summary": r[6],
                    "event_count": r[7],
                    "detection_count": r[8],
                }
                ep_lines.append(canonical_json(ep_dict))

            ep_bytes = ("\n".join(ep_lines) + ("\n" if ep_lines else "")).encode("utf-8")
            parts.append(self._write_part_bytes(out_dir, "episodes.ndjson", ep_bytes, lines=len(ep_lines)))

            # 5. observations.ndjson
            try:
                obs_rows = conn.execute(
                    "SELECT observation_id, schema_version, capability, observed_at_utc, "
                    "status, value_json FROM observations "
                    "WHERE observed_at_utc >= ? AND observed_at_utc <= ? "
                    "ORDER BY observed_at_utc ASC, observation_id ASC;",
                    (from_iso, to_iso),
                ).fetchall()
            except Exception:
                obs_rows = []
            counts["observations"] = len(obs_rows)

            obs_lines: list[str] = []
            for r in obs_rows:
                obs_dict = {
                    "observation_id": r[0],
                    "schema_version": r[1],
                    "capability": r[2],
                    "observed_at_utc": r[3],
                    "status": r[4],
                    "value": json.loads(r[5]) if r[5] else {},
                }
                obs_lines.append(canonical_json(obs_dict))

            obs_bytes = ("\n".join(obs_lines) + ("\n" if obs_lines else "")).encode("utf-8")
            parts.append(self._write_part_bytes(out_dir, "observations.ndjson", obs_bytes, lines=len(obs_lines)))

            conn.close()
        else:
            warnings.append({"code": "store_not_found", "message": "Database not found at export time"})

        # 6. coverage.json
        cov_dict = {
            "earliest_retained_utc": earliest_retained_utc,
            "latest_retained_utc": latest_retained_utc,
            "requested_from_utc": from_iso,
            "requested_to_utc": to_iso,
            "clamped": False,
            "partial": False,
        }
        cov_bytes = (canonical_json(cov_dict) + "\n").encode("utf-8")
        parts.append(self._write_part_bytes(out_dir, "coverage.json", cov_bytes, lines=1))

        # 7. capabilities.json
        caps_list: list[dict[str, Any]] = []
        if app and hasattr(app, "probe"):
            try:
                results = app.probe.cached_results or app.probe.probe_all()
                for cap, res in sorted(results.items(), key=lambda x: x[0].value):
                    caps_list.append({
                        "capability": cap.value,
                        "status": res.status.value,
                        "requires_elevation": res.requires_elevation,
                        "has_elevation": res.has_elevation,
                    })
            except Exception:
                pass
        caps_bytes = (canonical_json(caps_list) + "\n").encode("utf-8")
        parts.append(self._write_part_bytes(out_dir, "capabilities.json", caps_bytes, lines=1))

        # 8. health.json
        health_dict: dict[str, Any] = {"storage_state": "OK"}
        if app and hasattr(app, "storage_engine"):
            try:
                stats = app.storage_engine.stats()
                state = stats.get("state")
                health_dict["storage_state"] = state.value if hasattr(state, "value") else str(state)
            except Exception:
                pass
        health_bytes = (canonical_json(health_dict) + "\n").encode("utf-8")
        parts.append(self._write_part_bytes(out_dir, "health.json", health_bytes, lines=1))

        # 9. Optional CSV parts if format == "csv"
        if export_format == "csv":
            # Generate events.csv with CSV sanitization
            csv_lines = ["event_id,event_type,occurred_at_utc,actor_identity,actor_display_name\r\n"]
            for line_str in event_lines:
                e = json.loads(line_str)
                row_str = format_csv_row([
                    e["event_id"],
                    e["event_type"],
                    e["occurred_at_utc"],
                    e.get("actor_identity") or "",
                    e.get("actor_display_name") or "",
                ])
                csv_lines.append(row_str)
            csv_bytes = "".join(csv_lines).encode("utf-8")
            parts.append(self._write_part_bytes(out_dir, "events.csv", csv_bytes, lines=len(csv_lines)))

        # Build & write manifest.json
        cmd_profile = "plain" if self._include_command_lines else "hashed"
        manifest = ExportManifest(
            bundle_schema_version=_BUNDLE_SCHEMA_VERSION,
            tool_version=_TOOL_VERSION,
            generated_at_utc=gen_iso,
            scope={"kind": "range", "from_utc": from_iso, "to_utc": to_iso, "clamped": False},
            retained_window={"earliest_utc": earliest_retained_utc, "latest_utc": latest_retained_utc},
            redaction={
                "profile": "default",
                "command_lines": cmd_profile,
                "paths": "basename_only",
                "salt_id": self._redactor.salt_id,
            },
            counts=counts,
            parts=tuple(parts),
            warnings=warnings,
        )

        manifest_bytes = (canonical_json(manifest.to_dict()) + "\n").encode("utf-8")
        (out_dir / "manifest.json").write_bytes(manifest_bytes)
        return manifest

    def _write_part_bytes(self, out_dir: Path, filename: str, data: bytes, lines: int) -> BundlePartInfo:
        target = out_dir / filename
        target.write_bytes(data)
        sha256 = hashlib.sha256(data).hexdigest()
        return BundlePartInfo(name=filename, bytes=len(data), sha256=sha256, lines=lines)

    def _redact_event_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Redact paths, command lines, and usernames inside event payloads."""
        if not payload:
            return {}
        result = dict(payload)
        if "command_line" in result and result["command_line"] and not self._include_command_lines:
            result["command_line"] = self._redactor.redact_command_line(result["command_line"])
        if "image_name" in result and result["image_name"]:
            result["image_name"] = self._redactor.redact_path(result["image_name"])
        if "path" in result and result["path"]:
            result["path"] = self._redactor.redact_path(result["path"])
        if "username" in result and result["username"]:
            result["username"] = self._redactor.redact_username(result["username"])
        return result

    def _redact_actor_identity(self, identity: str | None) -> str | None:
        if not identity:
            return None
        return identity

    def _redact_path(self, path: str | None) -> str | None:
        return self._redactor.redact_path(path)
