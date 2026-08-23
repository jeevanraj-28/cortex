"""Event repository write path with atomic observation link creation."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from cortex_v1.core.events.envelope import Event
from cortex_v1.core.events.serialization import canonical_json, fingerprint
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.core.storage.writer import Statement, WriteUnit

__all__ = ["EventRepository"]

_INSERT_EVENT_SQL = (
    "INSERT INTO events ("
    "event_id, event_type, schema_version, lane, occurred_at_utc, observed_at_utc, "
    "monotonic_ts, actor_kind, actor_identity, actor_display_name, resource_kind, "
    "resource_identity, resource_display_name, completeness, source_status, "
    "sampling_interval_seconds, quality_notes_json, coalesced_count, payload_json, "
    "payload_fingerprint, episode_id, ingested_at_utc"
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(event_id) DO NOTHING;"
)

_INSERT_OBS_LINK_SQL = (
    "INSERT INTO event_observation_links ("
    "event_id, observation_id, position"
    ") VALUES (?, ?, ?) "
    "ON CONFLICT(event_id, observation_id) DO NOTHING;"
)

_SET_EPISODE_SQL = (
    "UPDATE events SET episode_id = ? WHERE event_id = ?;"
)


class EventRepository:
    """Synchronously creates WriteUnits for events and observation links."""

    def append(self, event: Event[Any], now_utc: datetime) -> WriteUnit:
        payload_json = canonical_json(event.payload)
        payload_fp = fingerprint(event.payload)
        quality_notes = canonical_json(event.quality.notes)
        occurred_at_str = format_utc(event.occurred_at_utc)
        observed_at_str = format_utc(event.observed_at_utc)
        ingested_at_str = format_utc(now_utc)

        actor_kind = event.actor.kind.value if event.actor else None
        actor_id = event.actor.identity if event.actor else None
        actor_name = event.actor.display_name if event.actor else None

        resource_kind = event.resource.kind.value if event.resource else None
        resource_id = event.resource.identity if event.resource else None
        resource_name = event.resource.display_name if event.resource else None

        event_stmt = Statement(
            sql=_INSERT_EVENT_SQL,
            params=(
                event.event_id,
                event.event_type.value,
                event.schema_version,
                event.lane.value,
                occurred_at_str,
                observed_at_str,
                event.monotonic_ts,
                actor_kind,
                actor_id,
                actor_name,
                resource_kind,
                resource_id,
                resource_name,
                event.quality.completeness.value,
                event.quality.source_status.value,
                event.quality.sampling_interval_seconds,
                quality_notes,
                event.coalesced_count,
                payload_json,
                payload_fp,
                None,
                ingested_at_str,
            ),
        )

        statements: list[Statement] = [event_stmt]
        for pos, obs_id in enumerate(event.source_observation_ids):
            statements.append(
                Statement(
                    sql=_INSERT_OBS_LINK_SQL,
                    params=(event.event_id, obs_id, pos),
                )
            )

        return WriteUnit(
            unit_name="append_event_with_observation_links",
            statements=tuple(statements),
            created_at_utc=now_utc,
        )

    def set_episode(self, event_ids: Sequence[str], episode_id: str, now_utc: datetime) -> WriteUnit:
        statements: list[Statement] = []
        for eid in event_ids:
            statements.append(
                Statement(
                    sql=_SET_EPISODE_SQL,
                    params=(episode_id, eid),
                )
            )

        return WriteUnit(
            unit_name="set_events_episode_id",
            statements=tuple(statements),
            created_at_utc=now_utc,
        )
