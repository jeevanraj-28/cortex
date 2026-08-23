"""Common helpers and base utilities for detection rules.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from cortex_v1.core.events.ids import CORTEX_ID_NAMESPACE

__all__ = [
    "generate_rule_detection_id",
]


def generate_rule_detection_id(
    rule_id: str,
    scope_key: str,
    occurred_at_utc: datetime,
    evidence_ids: tuple[str, ...],
) -> str:
    """Generate a deterministic UUID5 detection ID from rule context and evidence."""
    payload_str = f"{rule_id}|{scope_key}|{occurred_at_utc.isoformat()}|{','.join(sorted(evidence_ids))}"
    return str(uuid.uuid5(CORTEX_ID_NAMESPACE, payload_str))
