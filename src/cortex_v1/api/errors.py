"""RFC 7807 Problem Details error definitions for Cortex HTTP API (§F.10.4).

Error responses use ``Content-Type: application/problem+json`` and never leak
internal exceptions, stack traces, file paths, SQL queries, or tokens.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cortex_v1.core.events.serialization import canonical_json

__all__ = ["ProblemDetail", "problem_response"]


@dataclass(frozen=True, slots=True)
class ProblemDetail:
    """RFC 7807 Problem Detail object (§F.10.4)."""

    status: int
    code: str
    title: str
    template_id: str
    instance: str
    slots: dict[str, str] = field(default_factory=dict)
    type: str = "about:blank"

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary matching §F.10.4 schema."""
        return {
            "type": self.type,
            "title": self.title,
            "status": self.status,
            "code": self.code,
            "template_id": self.template_id,
            "slots": self.slots,
            "instance": self.instance,
        }

    def to_json(self) -> str:
        """Serialize canonically."""
        return canonical_json(self.to_dict())


def problem_response(
    status: int,
    code: str,
    title: str,
    template_id: str,
    instance: str,
    slots: dict[str, str] | None = None,
) -> tuple[int, str, bytes]:
    """Helper to construct (status_code, content_type, body_bytes) for problem details."""
    detail = ProblemDetail(
        status=status,
        code=code,
        title=title,
        template_id=template_id,
        instance=instance,
        slots=slots or {},
    )
    body = (detail.to_json() + "\n").encode("utf-8")
    return status, "application/problem+json", body
