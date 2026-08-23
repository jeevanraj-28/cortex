"""Episode restart recovery logic (§F.11.6).

At startup, before any new event is ingested, close_orphaned_open_episodes
is invoked to find every episode still in state 'open' from a previous process instance.
Each orphaned episode is transitioned to state='closed', marked completeness='degraded',
given close_reason=PROCESS_RESTART, and has the lost in-memory correlation state note
appended to its missing_evidence_json.

Episodes are never resumed across a process restart.
"""
from __future__ import annotations

import pathlib
import sqlite3
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from cortex_v1.core.episodes.contracts import EpisodeCloseReason
from cortex_v1.core.storage.writer import WriteUnit

if TYPE_CHECKING:
    from cortex_v1.core.storage.repositories.episodes import EpisodeRepository

__all__ = ["close_orphaned_open_episodes"]

_SELECT_OPEN_ORPHANS_SQL = (
    "SELECT episode_id, episode_version, missing_evidence_json "
    "FROM episodes "
    "WHERE state = 'open' "
    "ORDER BY opened_at_utc ASC, episode_id ASC;"
)


def close_orphaned_open_episodes(
    repo: EpisodeRepository,
    db_path: pathlib.Path | str,
    reason: EpisodeCloseReason = EpisodeCloseReason.PROCESS_RESTART,
    now_utc: datetime | None = None,
) -> tuple[WriteUnit, ...]:
    """Find all open episodes in SQLite storage and build WriteUnits to force-close them.

    Args:
        repo: EpisodeRepository instance providing unit generation.
        db_path: Path to the SQLite database file.
        reason: EpisodeCloseReason explaining why open episodes are closed (default: PROCESS_RESTART).
        now_utc: Current UTC timestamp parameter (injected).

    Returns:
        A tuple of WriteUnit objects ready to be submitted to StorageWriter.
    """
    if now_utc is None:
        raise ValueError("now_utc must be provided explicitly")

    path = pathlib.Path(db_path)
    if not path.exists():
        return ()

    conn = sqlite3.connect(path, timeout=5.0)
    try:
        cursor = conn.execute(_SELECT_OPEN_ORPHANS_SQL)
        rows: Sequence[tuple[str, int, str]] = cursor.fetchall()
    finally:
        conn.close()

    units: list[WriteUnit] = []
    for episode_id, episode_version, missing_evidence_json in rows:
        unit = repo.build_restart_close_unit(
            episode_id=episode_id,
            episode_version=episode_version,
            now_utc=now_utc,
            existing_missing_evidence_json=missing_evidence_json,
        )
        units.append(unit)

    return tuple(units)
