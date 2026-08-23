"""Detection repository write path with atomic evidence linkage."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from cortex_v1.core.detection.contracts import Detection
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.core.storage.writer import Statement, WriteUnit

__all__ = ["DetectionRepository"]

_INSERT_DETECTION_SQL = (
    "INSERT INTO detections ("
    "detection_id, rule_id, rule_version, scope_key, detected_at_utc, "
    "window_start_utc, window_end_utc, severity, confidence, summary, "
    "evidence_truncated, limitations_json, recurrence_count, first_seen_utc, "
    "last_seen_utc, episode_id, ingested_at_utc"
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(detection_id) DO NOTHING;"
)

_INSERT_EVIDENCE_LINK_SQL = (
    "INSERT INTO evidence_links ("
    "detection_id, kind, identifier, position"
    ") VALUES (?, ?, ?, ?) "
    "ON CONFLICT(detection_id, kind, identifier) DO NOTHING;"
)

_SET_DETECTION_EPISODE_SQL = (
    "UPDATE detections SET episode_id = ? WHERE detection_id = ?;"
)


class DetectionRepository:
    """Synchronously creates WriteUnits for detections and evidence links."""

    def append(self, detection: Detection, now_utc: datetime) -> WriteUnit:
        detected_at_str = format_utc(detection.detected_at_utc)
        window_start_str = format_utc(detection.window_start_utc)
        window_end_str = format_utc(detection.window_end_utc)
        first_seen_str = format_utc(detection.first_seen_utc)
        last_seen_str = format_utc(detection.last_seen_utc)
        ingested_at_str = format_utc(now_utc)
        limitations_json = canonical_json(detection.limitations)

        det_stmt = Statement(
            sql=_INSERT_DETECTION_SQL,
            params=(
                detection.detection_id,
                detection.rule_id,
                detection.rule_version,
                detection.scope_key,
                detected_at_str,
                window_start_str,
                window_end_str,
                detection.severity.value,
                detection.confidence.value,
                detection.summary,
                1 if detection.evidence_truncated else 0,
                limitations_json,
                detection.recurrence_count,
                first_seen_str,
                last_seen_str,
                None,
                ingested_at_str,
            ),
        )

        statements: list[Statement] = [det_stmt]
        for pos, ev in enumerate(detection.evidence):
            statements.append(
                Statement(
                    sql=_INSERT_EVIDENCE_LINK_SQL,
                    params=(detection.detection_id, ev.kind.value, ev.identifier, pos),
                )
            )

        return WriteUnit(
            unit_name="append_detection_with_evidence_links",
            statements=tuple(statements),
            created_at_utc=now_utc,
        )

    def set_episode(self, detection_ids: Sequence[str], episode_id: str, now_utc: datetime) -> WriteUnit:
        statements: list[Statement] = []
        for did in detection_ids:
            statements.append(
                Statement(
                    sql=_SET_DETECTION_EPISODE_SQL,
                    params=(episode_id, did),
                )
            )

        return WriteUnit(
            unit_name="set_detections_episode_id",
            statements=tuple(statements),
            created_at_utc=now_utc,
        )
