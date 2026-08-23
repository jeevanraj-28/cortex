"""Timeline query engine implementing the 5 core queries (§F.12).

Queries:
  1. what_happened(from_utc, to_utc, *, actor=None, event_type=None, limit, cursor) -> TimelinePage
  2. what_changed_before(anchor_utc, *, lookback_seconds, limit, cursor) -> TimelinePage
  3. activity_for_actor(actor_identity, from_utc, to_utc, limit, cursor) -> TimelinePage
  4. similar_episodes(episode_id, *, limit) -> tuple[EpisodeSimilarity, ...]
  5. has_happened_before(rule_id, scope_key, *, before_utc) -> RecurrenceAnswer

Guarantees:
  - Keyset pagination only. No OFFSET.
  - Page size capped at max_page_size regardless of requested limit.
  - Every page returns mandatory RetentionCoverage.
  - Total and stable deterministic ordering on all result sets.
  - Integer-only similarity scoring sorted by (-score, episode_id ASC).
  - Three-valued recurrence answer ("yes", "no_within_retention", "unknown_insufficient_coverage").
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Generator
from datetime import datetime, timedelta
from typing import Any

from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.events.serialization import fingerprint
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.timeformat import format_utc, parse_utc
from cortex_v1.core.timeline.contracts import (
    EpisodeSimilarity,
    RecurrenceAnswer,
    RetentionCoverage,
    TimelineItem,
    TimelinePage,
)
from cortex_v1.core.timeline.cursors import decode_cursor, encode_cursor
from cortex_v1.core.timeline.similarity import calculate_episode_similarity

__all__ = ["TimelineEngine"]


def _format_time_delta_human(delta: timedelta) -> str:
    total_seconds = max(0, int(delta.total_seconds()))
    if total_seconds < 60:
        return f"{total_seconds}s"
    minutes, seconds = divmod(total_seconds, 60)
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h"
    days, hours = divmod(hours, 24)
    return f"{days}d"


class TimelineEngine:
    """Read-only query engine over stored events, detections, and episodes."""

    def __init__(
        self,
        config: StorageConfig,
        storage_engine: StorageEngine,
    ) -> None:
        self._config = config
        self._engine = storage_engine

    @contextlib.contextmanager
    def _acquire_conn(self) -> Generator[sqlite3.Connection, None, None]:
        """Acquire a read connection from the engine pool or create a fallback read connection."""
        if self._engine._reader_pool is not None and not self._engine._reader_pool._closed:
            with self._engine.acquire_reader() as conn:
                yield conn
        else:
            db_path = self._config.database_path.as_posix()
            uri = f"file:{db_path}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, isolation_level=None)
            conn.execute("PRAGMA query_only = ON;")
            conn.execute("PRAGMA foreign_keys = ON;")
            try:
                yield conn
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Retention boundary query helper
    # ------------------------------------------------------------------

    def _get_retention_coverage(
        self,
        table_name: str,
        timestamp_column: str,
        requested_from_utc: datetime,
        requested_to_utc: datetime,
    ) -> RetentionCoverage:
        """Query MIN and MAX timestamps from table to compute exact RetentionCoverage."""
        query = f"SELECT MIN({timestamp_column}), MAX({timestamp_column}) FROM {table_name};"  # noqa: S608 (table_name is fixed internal constant)
        with self._acquire_conn() as conn:
            row = conn.execute(query).fetchone()

        earliest_utc: datetime | None = None
        latest_utc: datetime | None = None

        if row and row[0] is not None:
            earliest_utc = parse_utc(row[0])
        if row and row[1] is not None:
            latest_utc = parse_utc(row[1])

        if earliest_utc is None:
            return RetentionCoverage(
                earliest_retained_utc=None,
                latest_retained_utc=None,
                requested_from_utc=requested_from_utc,
                requested_to_utc=requested_to_utc,
                fully_covered=False,
                uncovered_reason="no retained records exist in database",
            )

        if requested_from_utc < earliest_utc:
            diff = earliest_utc - requested_from_utc
            human_diff = _format_time_delta_human(diff)
            return RetentionCoverage(
                earliest_retained_utc=earliest_utc,
                latest_retained_utc=latest_utc,
                requested_from_utc=requested_from_utc,
                requested_to_utc=requested_to_utc,
                fully_covered=False,
                uncovered_reason=(
                    f"requested range starts {human_diff} before the earliest retained record ({format_utc(earliest_utc)})"
                ),
            )

        return RetentionCoverage(
            earliest_retained_utc=earliest_utc,
            latest_retained_utc=latest_utc,
            requested_from_utc=requested_from_utc,
            requested_to_utc=requested_to_utc,
            fully_covered=True,
            uncovered_reason=None,
        )

    # ------------------------------------------------------------------
    # Query 1: what_happened
    # ------------------------------------------------------------------

    def what_happened(
        self,
        from_utc: datetime,
        to_utc: datetime,
        *,
        actor: str | None = None,
        event_type: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> TimelinePage:
        """Query chronological activity within [from_utc, to_utc] with keyset pagination."""
        capped_limit = min(max(1, limit), self._config.max_page_size)

        # Build query fingerprint to bind cursor
        q_params: dict[str, Any] = {
            "query": "what_happened",
            "from_utc": format_utc(from_utc),
            "to_utc": format_utc(to_utc),
            "actor": actor,
            "event_type": event_type,
        }
        q_fingerprint = fingerprint(q_params)

        # Parse cursor if present
        after_ts_str: str | None = None
        after_id: str | None = None
        if cursor is not None:
            cursor_dt, cursor_id = decode_cursor(cursor, expected_query_fingerprint=q_fingerprint)
            after_ts_str = format_utc(cursor_dt)
            after_id = cursor_id

        coverage = self._get_retention_coverage("events", "occurred_at_utc", from_utc, to_utc)

        where_clauses: list[str] = [
            "occurred_at_utc >= ?",
            "occurred_at_utc <= ?",
        ]
        sql_params: list[Any] = [format_utc(from_utc), format_utc(to_utc)]

        if actor is not None:
            where_clauses.append("(actor_identity = ? OR actor_display_name = ?)")
            sql_params.extend([actor, actor])

        if event_type is not None:
            where_clauses.append("event_type = ?")
            sql_params.append(event_type)

        if after_ts_str is not None and after_id is not None:
            where_clauses.append("(occurred_at_utc > ? OR (occurred_at_utc = ? AND event_id > ?))")
            sql_params.extend([after_ts_str, after_ts_str, after_id])

        where_sql = " AND ".join(where_clauses)
        sql = (
            f"SELECT event_id, event_type, occurred_at_utc, actor_identity, actor_display_name, "
            f"payload_json, episode_id "
            f"FROM events WHERE {where_sql} "
            f"ORDER BY occurred_at_utc ASC, event_id ASC "
            f"LIMIT ?;"
        )
        sql_params.append(capped_limit + 1)

        with self._acquire_conn() as conn:
            rows = conn.execute(sql, sql_params).fetchall()

        items: list[TimelineItem] = []
        has_more = len(rows) > capped_limit
        page_rows = rows[:capped_limit]

        for r in page_rows:
            event_id, ev_type, occ_str, act_id, act_disp, payload_str, ep_id = r
            occ_dt = parse_utc(occ_str)
            try:
                payload_dict = json.loads(payload_str)
            except Exception:
                payload_dict = {}

            summary = f"{act_disp or act_id or 'unknown'}: {ev_type}"
            items.append(TimelineItem(
                item_id=event_id,
                item_kind="event",
                occurred_at_utc=occ_dt,
                event_type=ev_type,
                actor_identity=act_id,
                actor_display_name=act_disp,
                summary=summary,
                episode_id=ep_id,
                details=payload_dict,
            ))

        next_cursor: str | None = None
        if has_more and items:
            last_item = items[-1]
            next_cursor = encode_cursor(
                occurred_at_utc=last_item.occurred_at_utc,
                item_id=last_item.item_id,
                query_fingerprint=q_fingerprint,
            )

        return TimelinePage(
            items=tuple(items),
            coverage=coverage,
            next_cursor=next_cursor,
            total_estimated=None,
        )

    # ------------------------------------------------------------------
    # Query 2: what_changed_before
    # ------------------------------------------------------------------

    def what_changed_before(
        self,
        anchor_utc: datetime,
        *,
        lookback_seconds: float = 3600.0,
        limit: int = 100,
        cursor: str | None = None,
    ) -> TimelinePage:
        """Query events preceding an anchor time within lookback_seconds window."""
        from_utc = anchor_utc - timedelta(seconds=max(0.0, lookback_seconds))
        return self.what_happened(
            from_utc=from_utc,
            to_utc=anchor_utc,
            limit=limit,
            cursor=cursor,
        )

    # ------------------------------------------------------------------
    # Query 3: activity_for_actor
    # ------------------------------------------------------------------

    def activity_for_actor(
        self,
        actor_identity: str,
        from_utc: datetime,
        to_utc: datetime,
        *,
        limit: int = 100,
        cursor: str | None = None,
    ) -> TimelinePage:
        """Query activity for a specific actor using full identity (e.g. pid:100@create_time)."""
        capped_limit = min(max(1, limit), self._config.max_page_size)

        q_params: dict[str, Any] = {
            "query": "activity_for_actor",
            "actor_identity": actor_identity,
            "from_utc": format_utc(from_utc),
            "to_utc": format_utc(to_utc),
        }
        q_fingerprint = fingerprint(q_params)

        after_ts_str: str | None = None
        after_id: str | None = None
        if cursor is not None:
            cursor_dt, cursor_id = decode_cursor(cursor, expected_query_fingerprint=q_fingerprint)
            after_ts_str = format_utc(cursor_dt)
            after_id = cursor_id

        coverage = self._get_retention_coverage("events", "occurred_at_utc", from_utc, to_utc)

        where_clauses: list[str] = [
            "occurred_at_utc >= ?",
            "occurred_at_utc <= ?",
            "actor_identity = ?",
        ]
        sql_params: list[Any] = [format_utc(from_utc), format_utc(to_utc), actor_identity]

        if after_ts_str is not None and after_id is not None:
            where_clauses.append("(occurred_at_utc > ? OR (occurred_at_utc = ? AND event_id > ?))")
            sql_params.extend([after_ts_str, after_ts_str, after_id])

        where_sql = " AND ".join(where_clauses)
        sql = (
            f"SELECT event_id, event_type, occurred_at_utc, actor_identity, actor_display_name, "
            f"payload_json, episode_id "
            f"FROM events WHERE {where_sql} "
            f"ORDER BY occurred_at_utc ASC, event_id ASC "
            f"LIMIT ?;"
        )
        sql_params.append(capped_limit + 1)

        with self._acquire_conn() as conn:
            rows = conn.execute(sql, sql_params).fetchall()

        items: list[TimelineItem] = []
        has_more = len(rows) > capped_limit
        page_rows = rows[:capped_limit]

        for r in page_rows:
            event_id, ev_type, occ_str, act_id, act_disp, payload_str, ep_id = r
            occ_dt = parse_utc(occ_str)
            try:
                payload_dict = json.loads(payload_str)
            except Exception:
                payload_dict = {}

            summary = f"{act_disp or act_id or 'unknown'}: {ev_type}"
            items.append(TimelineItem(
                item_id=event_id,
                item_kind="event",
                occurred_at_utc=occ_dt,
                event_type=ev_type,
                actor_identity=act_id,
                actor_display_name=act_disp,
                summary=summary,
                episode_id=ep_id,
                details=payload_dict,
            ))

        next_cursor: str | None = None
        if has_more and items:
            last_item = items[-1]
            next_cursor = encode_cursor(
                occurred_at_utc=last_item.occurred_at_utc,
                item_id=last_item.item_id,
                query_fingerprint=q_fingerprint,
            )

        return TimelinePage(
            items=tuple(items),
            coverage=coverage,
            next_cursor=next_cursor,
            total_estimated=None,
        )

    # ------------------------------------------------------------------
    # Query 4: similar_episodes
    # ------------------------------------------------------------------

    def similar_episodes(
        self,
        episode_id: str,
        *,
        limit: int = 10,
    ) -> tuple[EpisodeSimilarity, ...]:
        """Find and rank episodes similar to the target episode using integer scoring."""
        with self._acquire_conn() as conn:
            # 1. Fetch target episode details
            target_row = conn.execute(
                "SELECT episode_id, primary_actor_identity, summary, opened_at_utc, last_activity_at_utc "
                "FROM episodes WHERE episode_id = ?;",
                (episode_id,),
            ).fetchone()

            if not target_row:
                return ()

            _, target_actor, _, t_open_str, t_last_str = target_row
            target_dur = max(0.0, (parse_utc(t_last_str) - parse_utc(t_open_str)).total_seconds())

            # Target event types
            ev_rows = conn.execute(
                "SELECT DISTINCT event_type FROM events WHERE episode_id = ?;",
                (episode_id,),
            ).fetchall()
            target_types = {r[0] for r in ev_rows}

            # Target detection rules
            det_rows = conn.execute(
                "SELECT DISTINCT rule_id FROM detections WHERE episode_id = ?;",
                (episode_id,),
            ).fetchall()
            target_rules = {r[0] for r in det_rows}

            # 2. Fetch candidate episodes (excluding target)
            candidate_rows = conn.execute(
                "SELECT episode_id, primary_actor_identity, summary, opened_at_utc, last_activity_at_utc "
                "FROM episodes WHERE episode_id != ? "
                "ORDER BY episode_id ASC;",
                (episode_id,),
            ).fetchall()

            similarities: list[EpisodeSimilarity] = []
            for cand in candidate_rows:
                cand_id, cand_actor, _, c_open_str, c_last_str = cand
                cand_dur = max(0.0, (parse_utc(c_last_str) - parse_utc(c_open_str)).total_seconds())

                c_ev_rows = conn.execute(
                    "SELECT DISTINCT event_type FROM events WHERE episode_id = ?;",
                    (cand_id,),
                ).fetchall()
                cand_types = {r[0] for r in c_ev_rows}

                c_det_rows = conn.execute(
                    "SELECT DISTINCT rule_id FROM detections WHERE episode_id = ?;",
                    (cand_id,),
                ).fetchall()
                cand_rules = {r[0] for r in c_det_rows}

                sim = calculate_episode_similarity(
                    target_episode_id=episode_id,
                    target_primary_actor=target_actor,
                    target_event_types=target_types,
                    target_rule_ids=target_rules,
                    target_duration_seconds=target_dur,
                    candidate_episode_id=cand_id,
                    candidate_primary_actor=cand_actor,
                    candidate_event_types=cand_types,
                    candidate_rule_ids=cand_rules,
                    candidate_duration_seconds=cand_dur,
                )
                similarities.append(sim)

        # Sort by (-score, episode_id ASC)
        similarities.sort(key=lambda s: (-s.score, s.episode_id))
        return tuple(similarities[:limit])

    # ------------------------------------------------------------------
    # Query 5: has_happened_before
    # ------------------------------------------------------------------

    def has_happened_before(
        self,
        rule_id: str,
        scope_key: str,
        *,
        before_utc: datetime,
    ) -> RecurrenceAnswer:
        """Answer recurrence questions with a three-valued honest answer (§F.12)."""
        coverage = self._get_retention_coverage(
            table_name="detections",
            timestamp_column="detected_at_utc",
            requested_from_utc=before_utc,
            requested_to_utc=before_utc,
        )

        before_str = format_utc(before_utc)
        sql = (
            "SELECT COUNT(*), MIN(detected_at_utc), MAX(detected_at_utc) "
            "FROM detections "
            "WHERE rule_id = ? AND scope_key = ? AND detected_at_utc < ?;"
        )

        with self._acquire_conn() as conn:
            row = conn.execute(sql, (rule_id, scope_key, before_str)).fetchone()

        count = row[0] if row else 0
        first_seen_utc: datetime | None = parse_utc(row[1]) if (row and row[1]) else None
        last_seen_utc: datetime | None = parse_utc(row[2]) if (row and row[2]) else None

        if count > 0:
            return RecurrenceAnswer(
                answer="yes",
                occurrence_count=count,
                first_seen_utc=first_seen_utc,
                last_seen_utc=last_seen_utc,
                coverage=coverage,
            )

        if coverage.earliest_retained_utc is None or before_utc <= coverage.earliest_retained_utc:
            return RecurrenceAnswer(
                answer="unknown_insufficient_coverage",
                occurrence_count=0,
                first_seen_utc=None,
                last_seen_utc=None,
                coverage=coverage,
            )

        return RecurrenceAnswer(
            answer="no_within_retention",
            occurrence_count=0,
            first_seen_utc=None,
            last_seen_utc=None,
            coverage=coverage,
        )
