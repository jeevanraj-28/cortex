"""Missing evidence derivation pipeline (§F.3.5).
"""
from __future__ import annotations

from cortex_v1.presentation.contracts import MissingReason
from cortex_v1.presentation.templates import TemplateId

__all__ = ["derive_missing_evidence"]


def derive_missing_evidence(
    *,
    unavailable_capabilities: list[tuple[str, str]] | None = None,
    missing_attribution_count: int = 0,
    unresolved_reference_count: int = 0,
    coverage_partial: bool = False,
    coverage_clamped: bool = False,
    truncated_count: int = 0,
    sampling_resolution_gap: int | None = None,
) -> tuple[tuple[str, MissingReason], ...]:
    """Derive ordered missing evidence records from observation state."""
    missing: list[tuple[str, MissingReason]] = []

    # 1. Capability unavailable
    if unavailable_capabilities:
        for cap, reason in unavailable_capabilities:
            missing.append(
                (f"capability_{cap}_{reason}", MissingReason.CAPABILITY_UNAVAILABLE)
            )

    # 2. Metric lacking attribution
    if missing_attribution_count > 0:
        missing.append(("process_attribution", MissingReason.ATTRIBUTION_UNAVAILABLE))

    # 3. Unresolved / pruned references
    if unresolved_reference_count > 0:
        missing.append(("retained_references", MissingReason.NOT_RETAINED))

    # 4. Coverage clamped or partial
    if coverage_clamped or coverage_partial:
        missing.append(("retention_coverage", MissingReason.NOT_RETAINED))

    # 5. Result truncation
    if truncated_count > 0:
        missing.append(("event_page_truncation", MissingReason.NOT_RETAINED))

    # 6. Sampling interval resolution
    if sampling_resolution_gap is not None:
        missing.append(("sampling_resolution", MissingReason.NOT_YET_OBSERVED))

    # 7. Fallback: missing_evidence is NEVER empty
    if not missing:
        missing.append(
            (TemplateId.M_NONE_IDENTIFIED_BY_DESIGN.value, MissingReason.NOT_PROBED)
        )

    return tuple(missing)
