"""Quantity and metric formatting (§F.2.4).
"""
from __future__ import annotations

from datetime import UTC, datetime

from cortex_v1.presentation.contracts import MissingReason, Quantity

__all__ = ["format_quantity"]

_MISSING_LABELS: dict[MissingReason, str] = {
    MissingReason.ATTRIBUTION_UNAVAILABLE: "attribution unavailable",
    MissingReason.CAPABILITY_UNAVAILABLE: "capability unavailable",
    MissingReason.CAPABILITY_UNSUPPORTED: "capability unsupported",
    MissingReason.NOT_RETAINED: "not retained",
    MissingReason.NOT_YET_OBSERVED: "not yet observed",
    MissingReason.NOT_PROBED: "not probed",
    MissingReason.OBSERVATION_FAILED: "observation failed",
}


def _format_bytes(bytes_val: int) -> str:
    """Format integer byte count into binary units (B, KB, MB, GB, TB)."""
    if bytes_val < 1024:
        return f"{bytes_val} B"
    kb = bytes_val / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024.0:
        return f"{mb:.1f} MB"
    gb = mb / 1024.0
    if gb < 1024.0:
        return f"{gb:.1f} GB"
    tb = gb / 1024.0
    return f"{tb:.1f} TB"


def _format_duration(total_seconds: int) -> str:
    """Format duration in seconds into <h>h<m>m<s>s format."""
    if total_seconds <= 0:
        return "0s"
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    s = total_seconds % 60

    parts: list[str] = []
    if h > 0:
        parts.append(f"{h}h")
    if m > 0:
        parts.append(f"{m}m")
    if s > 0 or not parts:
        parts.append(f"{s}s")
    return "".join(parts)


def format_quantity(q: Quantity, *, now_utc: datetime | None = None) -> str:
    """Format a Quantity domain object into a human-readable display string."""
    if q.value is None:
        if q.missing_reason is not None:
            return _MISSING_LABELS.get(q.missing_reason, str(q.missing_reason.value))
        return "unknown"

    unit = q.unit.lower()
    val = q.value

    if unit == "pct":
        # Scale 1: tenths of a percent (e.g. 415 -> 41.5%)
        actual_val = val / (10.0 ** q.scale) if q.scale > 0 else float(val)
        return f"{actual_val:.1f}%"

    if unit == "bytes":
        return _format_bytes(val)

    if unit == "bytes_per_s":
        base_str = _format_bytes(val)
        return f"{base_str}/s"

    if unit == "count":
        return str(val)

    if unit == "ms":
        return f"{val} ms"

    if unit == "seconds":
        return f"{val}s"

    if unit == "duration":
        return _format_duration(val)

    if unit == "timestamp_abs":
        if q.observed_at_utc:
            dt = q.observed_at_utc.astimezone(UTC)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        return "unknown"

    if unit == "timestamp_rel":
        if q.observed_at_utc and now_utc:
            diff = (now_utc - q.observed_at_utc).total_seconds()
            if diff < 0:
                return "in the future"
            if diff < 60:
                return f"{int(diff)}s ago"
            if diff < 3600:
                return f"{int(diff // 60)}m ago"
            return f"{int(diff // 3600)}h ago"
        return "unknown"

    return f"{val} {q.unit}"
