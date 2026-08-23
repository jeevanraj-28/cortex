"""Keyset pagination cursor encoding and decoding (§F.12).

The cursor is base64(canonical_json({"k": [occurred_at_utc, id], "q": query_fingerprint})).
A cursor whose query_fingerprint does not match the current query raises InvalidCursorError.
Contains no internal rowid or implementation details.
"""
from __future__ import annotations

import base64
import json
from datetime import datetime

from cortex_v1.core.events.serialization import canonical_json
from cortex_v1.core.storage.timeformat import format_utc, parse_utc
from cortex_v1.core.timeline.contracts import InvalidCursorError

__all__ = ["encode_cursor", "decode_cursor"]


def encode_cursor(
    *,
    occurred_at_utc: datetime,
    item_id: str,
    query_fingerprint: str,
) -> str:
    """Encode keyset position into an opaque base64 string tied to a query fingerprint."""
    payload = {
        "k": [format_utc(occurred_at_utc), item_id],
        "q": query_fingerprint,
    }
    raw = canonical_json(payload).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def decode_cursor(
    cursor: str,
    *,
    expected_query_fingerprint: str,
) -> tuple[datetime, str]:
    """Decode and validate a keyset pagination cursor.

    Args:
        cursor: Base64-encoded cursor string.
        expected_query_fingerprint: The fingerprint of the query currently executing.

    Returns:
        tuple[datetime, str] of (occurred_at_utc, item_id).

    Raises:
        InvalidCursorError: If the cursor is malformed, invalid JSON, or fingerprint mismatches.
    """
    if not cursor or not isinstance(cursor, str):
        raise InvalidCursorError("Cursor string must be non-empty")

    try:
        raw = base64.b64decode(cursor.encode("ascii"), validate=True)
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise InvalidCursorError(f"Malformed cursor encoding: {exc}") from exc

    if not isinstance(data, dict):
        raise InvalidCursorError("Cursor data must be a dictionary")

    if set(data.keys()) != {"k", "q"}:
        raise InvalidCursorError("Cursor must only contain keys 'k' and 'q'")

    q_fp = data.get("q")
    if q_fp != expected_query_fingerprint:
        raise InvalidCursorError(
            f"Cursor query fingerprint mismatch: expected {expected_query_fingerprint!r}, got {q_fp!r}"
        )

    k_val = data.get("k")
    if not isinstance(k_val, (list, tuple)) or len(k_val) != 2:
        raise InvalidCursorError("Cursor 'k' field must be a 2-element list [occurred_at_utc, item_id]")

    ts_str, item_id = k_val
    if not isinstance(ts_str, str) or not isinstance(item_id, str):
        raise InvalidCursorError("Cursor keys must be strings")

    try:
        dt = parse_utc(ts_str)
    except Exception as exc:
        raise InvalidCursorError(f"Invalid timestamp in cursor: {exc}") from exc

    return dt, item_id
