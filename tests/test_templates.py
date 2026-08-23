"""Tests for template catalogue, slot rendering, and quantity formatting (§F.2).
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex_v1.presentation.contracts import MissingReason, Quantity
from cortex_v1.presentation.formatting import format_quantity
from cortex_v1.presentation.templates import (
    TEMPLATES,
    TemplateId,
    render_template,
)

_NOW = datetime(2026, 8, 23, 16, 28, 17, tzinfo=UTC)


def test_every_template_id_has_a_template_and_is_reachable() -> None:
    """Ensure every enum member of TemplateId is defined in TEMPLATES."""
    for tid in TemplateId:
        assert tid.value in TEMPLATES, f"TemplateId {tid.name} missing from TEMPLATES"
        tmpl = TEMPLATES[tid.value]
        assert tmpl.template_id == tid.value
        assert tmpl.version >= 1
        assert isinstance(tmpl.text, str)
        assert len(tmpl.text) > 0


def test_render_template_valid() -> None:
    """Render a known template with valid slots."""
    res = render_template(
        TemplateId.F_CPU_ROSE,
        {"from_pct": "22.0%", "to_pct": "91.5%", "samples": "6"},
    )
    assert res == "cpu utilisation rose from 22.0% to 91.5% over 6 samples"


def test_render_template_rejects_missing_and_extra_slots() -> None:
    """Missing or extra slots must raise ValueError."""
    # Missing slot
    with pytest.raises(ValueError, match="missing required slots"):
        render_template(TemplateId.F_CPU_ROSE, {"from_pct": "22.0%", "to_pct": "91.5%"})

    # Extra slot
    with pytest.raises(ValueError, match="unexpected extra slots"):
        render_template(
            TemplateId.F_CPU_ROSE,
            {"from_pct": "22.0%", "to_pct": "91.5%", "samples": "6", "bogus": "value"},
        )


def test_format_quantity_table() -> None:
    """Verify the formatting table for all supported units and missing reasons."""
    # 1. pct (scale 1: tenths of a percent)
    q_pct = Quantity(415, "pct", 1, None, ("ref-1",), _NOW)
    assert format_quantity(q_pct) == "41.5%"

    # 2. bytes (binary units: B, KB, MB, GB, TB)
    q_bytes_0 = Quantity(0, "bytes", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_bytes_0) == "0 B"

    q_bytes_small = Quantity(500, "bytes", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_bytes_small) == "500 B"

    q_bytes_gb = Quantity(1_500_000_000, "bytes", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_bytes_gb) == "1.4 GB"

    # 3. bytes_per_s
    q_rate = Quantity(2_200_000, "bytes_per_s", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_rate) == "2.1 MB/s"

    # 4. count
    q_count = Quantity(1423, "count", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_count) == "1423"

    # 5. ms
    q_ms = Quantity(84, "ms", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_ms) == "84 ms"

    # 6. seconds
    q_sec = Quantity(12, "seconds", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_sec) == "12s"

    # 7. duration
    q_dur = Quantity(200, "duration", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_dur) == "3m20s"

    q_dur_h = Quantity(3665, "duration", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_dur_h) == "1h1m5s"

    # 8. timestamp_abs
    q_ts = Quantity(0, "timestamp_abs", 0, None, ("ref-1",), _NOW)
    assert format_quantity(q_ts) == "2026-08-23T16:28:17Z"

    # 9. missing reason
    q_miss = Quantity(None, "pct", 1, MissingReason.ATTRIBUTION_UNAVAILABLE, (), None)
    assert format_quantity(q_miss) == "attribution unavailable"
