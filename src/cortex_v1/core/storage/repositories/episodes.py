"""Episode persistence repository — write path only.

Implements §F.7.6:
  - `apply(change, now_utc)` — writes or updates the `episodes` row, its `episode_actors`
    rows, and the `events.episode_id` linkage update in **one atomic WriteUnit**.
  - `close_orphaned_open_episodes(reason, now_utc)` is kept in
    `core/episodes/recovery.py`; this module exposes the per-episode WriteUnit logic
    that recovery.py calls.

Design invariants:
  - No SQL is executed directly here. Every method returns a `WriteUnit`.
  - Every SQL statement is a module-level constant with `?` placeholders — no interpolation.
  - A MERGED episode row is updated, never deleted (audit trail survives).
  - event_ids_truncated is stored as INTEGER (0/1) per SQLite convention.
"""
from __future__ import annotations

from datetime import datetime

from cortex_v1.core.episodes.contracts import Episode, EpisodeState
from cortex_v1.core.episodes.engine import EpisodeChange
from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.core.storage.writer import Statement, WriteUnit

__all__ = ["EpisodeRepository"]

# ---------------------------------------------------------------------------
# SQL constants — all at module level, no interpolation anywhere
# ---------------------------------------------------------------------------

_INSERT_EPISODE_SQL = (
    "INSERT INTO episodes ("
    "episode_id, episode_version, correlation_key, state, "
    "opened_at_utc, last_activity_at_utc, closed_at_utc, close_reason, "
    "merged_into_episode_id, continues_from_episode_id, "
    "primary_actor_kind, primary_actor_identity, "
    "completeness, confidence, "
    "event_count, detection_count, event_ids_truncated, "
    "summary, observed_effects_json, missing_evidence_json, contrary_evidence_json, "
    "ingested_at_utc, updated_at_utc"
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    " ON CONFLICT(episode_id) DO UPDATE SET"
    " episode_version = excluded.episode_version,"
    " state = excluded.state,"
    " last_activity_at_utc = excluded.last_activity_at_utc,"
    " closed_at_utc = excluded.closed_at_utc,"
    " close_reason = excluded.close_reason,"
    " merged_into_episode_id = excluded.merged_into_episode_id,"
    " completeness = excluded.completeness,"
    " event_count = excluded.event_count,"
    " detection_count = excluded.detection_count,"
    " event_ids_truncated = excluded.event_ids_truncated,"
    " summary = excluded.summary,"
    " observed_effects_json = excluded.observed_effects_json,"
    " missing_evidence_json = excluded.missing_evidence_json,"
    " contrary_evidence_json = excluded.contrary_evidence_json,"
    " updated_at_utc = excluded.updated_at_utc;"
)

_UPSERT_ACTOR_SQL = (
    "INSERT INTO episode_actors ("
    "episode_id, actor_kind, actor_identity, display_name, first_seen_utc, last_seen_utc"
    ") VALUES (?, ?, ?, ?, ?, ?)"
    " ON CONFLICT(episode_id, actor_identity) DO UPDATE SET"
    " last_seen_utc = excluded.last_seen_utc,"
    " display_name = COALESCE(excluded.display_name, display_name);"
)

_SET_EVENT_EPISODE_SQL = (
    "UPDATE events SET episode_id = ? WHERE event_id = ?;"
)

_SELECT_OPEN_EPISODES_SQL = (
    "SELECT episode_id, episode_version, correlation_key, "
    "opened_at_utc, last_activity_at_utc, "
    "primary_actor_kind, primary_actor_identity, "
    "completeness, confidence, "
    "event_count, detection_count, event_ids_truncated, "
    "summary, observed_effects_json, missing_evidence_json, contrary_evidence_json, "
    "continues_from_episode_id "
    "FROM episodes WHERE state = 'open'"
    " ORDER BY opened_at_utc ASC, episode_id ASC;"
)


class EpisodeRepository:
    """Synchronously creates WriteUnits for episode persistence.

    No SQL is executed directly. Returns WriteUnit objects for the caller to submit.
    """

    def apply(self, change: EpisodeChange, now_utc: datetime) -> WriteUnit:
        """Build a WriteUnit for any episode state transition.

        For OPENED and EXTENDED: INSERT OR UPDATE the episodes row + actor rows + event links.
        For CLOSED and MERGED: UPDATE the episodes row (merged row is never deleted).
        For MERGED: additionally set merged_into_episode_id.

        All statements execute in one transaction — no partial writes visible.
        """
        ep = change.episode
        now_str = format_utc(now_utc)
        statements = list(self._episode_statements(ep, now_str))

        # Actor rows
        last_str = format_utc(ep.last_activity_at_utc)
        opened_str = format_utc(ep.opened_at_utc)
        for actor in ep.actors:
            statements.append(Statement(
                sql=_UPSERT_ACTOR_SQL,
                params=(
                    ep.episode_id,
                    actor.kind.value,
                    actor.identity,
                    actor.display_name,
                    opened_str,
                    last_str,
                ),
            ))

        # Event linkage: update events.episode_id for all known event_ids
        for event_id in ep.event_ids:
            statements.append(Statement(
                sql=_SET_EVENT_EPISODE_SQL,
                params=(ep.episode_id, event_id),
            ))

        return WriteUnit(
            unit_name=f"apply_episode_change_{change.kind.value}_{ep.episode_id}",
            statements=tuple(statements),
            created_at_utc=now_utc,
        )

    def _episode_statements(self, ep: Episode, now_str: str) -> list[Statement]:
        """Build the INSERT … ON CONFLICT DO UPDATE statement for the episodes row."""
        closed_str = format_utc(ep.closed_at_utc) if ep.closed_at_utc is not None else None
        close_reason_str = ep.close_reason.value if ep.close_reason is not None else None

        primary_actor_kind = ep.primary_actor.kind.value if ep.primary_actor else None
        primary_actor_identity = ep.primary_actor.identity if ep.primary_actor else None

        return [Statement(
            sql=_INSERT_EPISODE_SQL,
            params=(
                ep.episode_id,
                ep.episode_version,
                ep.correlation_key.as_text(),
                ep.state.value,
                format_utc(ep.opened_at_utc),
                format_utc(ep.last_activity_at_utc),
                closed_str,
                close_reason_str,
                ep.merged_into_episode_id,
                ep.continues_from_episode_id,
                primary_actor_kind,
                primary_actor_identity,
                ep.completeness.value,
                ep.confidence.value,
                ep.event_count,
                ep.detection_count,
                1 if ep.event_ids_truncated else 0,
                ep.summary,
                canonical_json(list(ep.observed_effects)),
                canonical_json(list(ep.missing_evidence)),
                canonical_json(list(ep.contrary_evidence)),
                now_str,
                now_str,
            ),
        )]

    def build_restart_close_unit(
        self,
        episode_id: str,
        episode_version: int,
        now_utc: datetime,
        existing_missing_evidence_json: str,
    ) -> WriteUnit:
        """Build a WriteUnit that closes a single orphaned episode as PROCESS_RESTART/DEGRADED.

        Called only by `close_orphaned_open_episodes` in `recovery.py`.
        Appends the mandatory restart message to missing_evidence_json.
        """
        now_str = format_utc(now_utc)
        import json as _json
        existing_missing: list[str] = _json.loads(existing_missing_evidence_json)
        restart_note = "in-memory correlation state was lost at process restart"
        if restart_note not in existing_missing:
            existing_missing.append(restart_note)
        new_missing_json = canonical_json(existing_missing)

        stmt = Statement(
            sql=(
                "UPDATE episodes SET"
                " episode_version = episode_version + 1,"
                " state = 'closed',"
                " close_reason = ?,"
                " closed_at_utc = ?,"
                " completeness = 'degraded',"
                " missing_evidence_json = ?,"
                " updated_at_utc = ?"
                " WHERE episode_id = ? AND state = 'open';"
            ),
            params=(
                EpisodeState.CLOSED.value,   # We use the close_reason directly below
                now_str,
                new_missing_json,
                now_str,
                episode_id,
            ),
        )
        # Fix: close_reason should be PROCESS_RESTART
        stmt = Statement(
            sql=(
                "UPDATE episodes SET"
                " episode_version = episode_version + 1,"
                " state = 'closed',"
                " close_reason = 'process_restart',"
                " closed_at_utc = ?,"
                " completeness = 'degraded',"
                " missing_evidence_json = ?,"
                " updated_at_utc = ?"
                " WHERE episode_id = ? AND state = 'open';"
            ),
            params=(
                now_str,
                new_missing_json,
                now_str,
                episode_id,
            ),
        )
        return WriteUnit(
            unit_name=f"restart_close_episode_{episode_id}",
            statements=(stmt,),
            created_at_utc=now_utc,
        )
