"""Canonical JSON serialization and fingerprinting.

Deterministic serialization is a Phase 3 gate: if the same event
produces different JSON on two runs, replay verification fails.

Rules:
- sort_keys=True, separators=(",", ":"), ensure_ascii=True
- datetimes → .isoformat().replace("+00:00", "Z")
- floats → repr()
- enums → .value
- tuples → lists
- dataclasses → dicts via recursive conversion
- sets → TypeError (set ordering is the classic determinism leak)
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import datetime
from enum import Enum
from typing import Any

__all__ = [
    "canonical_json",
    "fingerprint",
]


def _to_serializable(value: object) -> Any:
    """Recursively convert a value to a JSON-serializable form."""
    if isinstance(value, set) or isinstance(value, frozenset):
        raise TypeError(
            f"Cannot serialize {type(value).__name__} — set ordering is "
            "non-deterministic. Use a tuple or sorted list instead."
        )
    if isinstance(value, datetime):
        iso = value.isoformat()
        return iso.replace("+00:00", "Z")
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: _to_serializable(getattr(value, f.name))
            for f in dataclasses.fields(value)
        }
    if isinstance(value, tuple):
        return [_to_serializable(item) for item in value]
    if isinstance(value, list):
        return [_to_serializable(item) for item in value]
    if isinstance(value, dict):
        return {
            _to_serializable(k): _to_serializable(v)
            for k, v in value.items()
        }
    if isinstance(value, float):
        return value  # json.dumps will use repr() via default float handling
    if value is None or isinstance(value, (bool, int, str)):
        return value
    raise TypeError(
        f"Cannot serialize {type(value).__name__} — "
        "add a case to _to_serializable"
    )


def canonical_json(value: object) -> str:
    """Produce deterministic JSON with sorted keys and no whitespace.

    Guarantees: same input → same output string, regardless of dict
    insertion order or platform. Sets raise TypeError.
    """
    serializable = _to_serializable(value)
    return json.dumps(
        serializable,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


def fingerprint(value: object) -> str:
    """SHA-256 hex digest of the canonical JSON representation.

    Two objects with identical canonical JSON have identical fingerprints.
    """
    return hashlib.sha256(
        canonical_json(value).encode("utf-8")
    ).hexdigest()
