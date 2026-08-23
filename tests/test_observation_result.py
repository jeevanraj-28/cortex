"""Tests for ObservationResult[T] invariants and behaviors.

Invariants tested:
1. sequence >= 1 must be integer.
2. status in {UNAVAILABLE, FAILED, TIMED_OUT, CANCELLED} => data is None.
3. status == SUCCESS => data is not None, quality.completeness == 1.0, error_code is None.
4. status == PARTIAL => data is not None, 0.0 <= completeness < 1.0, quality names missing fields or notes.
5. status in {FAILED, TIMED_OUT} => error_code is required.
6. Derived properties: success and is_valid.
7. Immutability (frozen dataclass).
"""

from __future__ import annotations

import pytest

from cortex_v1.core.contracts import (
    CapabilityStatus,
    ObservationQuality,
    ObservationResult,
    ObservationStatus,
)


def _make_result(
    *,
    observation_id: str = "obs-001",
    observer_id: str = "cpu",
    observer_version: str = "1.0.0",
    sequence: int = 1,
    observed_at_utc: str = "2026-08-22T00:00:00+00:00",
    monotonic_ts: float = 1000.0,
    duration_ms: float = 1.5,
    status: ObservationStatus = ObservationStatus.SUCCESS,
    data: object | None = "sample_data",
    quality: ObservationQuality | None = None,
    capability_status: CapabilityStatus = CapabilityStatus.SUPPORTED,
    mechanism: str = "psutil.cpu_percent",
    error_code: str | None = None,
    error_detail: str | None = None,
) -> ObservationResult[object]:
    """Helper to construct ObservationResult with valid defaults."""
    if quality is None:
        if status == ObservationStatus.SUCCESS:
            quality = ObservationQuality(completeness=1.0)
        elif status == ObservationStatus.PARTIAL:
            quality = ObservationQuality(completeness=0.5, missing_fields=("core_2",))
        else:
            quality = ObservationQuality(completeness=0.0)
    return ObservationResult(
        observation_id=observation_id,
        observer_id=observer_id,
        observer_version=observer_version,
        sequence=sequence,
        observed_at_utc=observed_at_utc,
        monotonic_ts=monotonic_ts,
        duration_ms=duration_ms,
        status=status,
        data=data,
        quality=quality,
        capability_status=capability_status,
        mechanism=mechanism,
        error_code=error_code,
        error_detail=error_detail,
    )


class TestObservationResultInvariants:
    def test_invariant_sequence_positive_integer(self) -> None:
        """sequence must be an integer >= 1."""
        res = _make_result(sequence=1)
        assert res.sequence == 1

        with pytest.raises(ValueError, match="sequence must be an integer >= 1"):
            _make_result(sequence=0)

        with pytest.raises(ValueError, match="sequence must be an integer >= 1"):
            _make_result(sequence=-5)

        with pytest.raises(ValueError, match="sequence must be an integer >= 1"):
            _make_result(sequence=1.5)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "status",
        [
            ObservationStatus.UNAVAILABLE,
            ObservationStatus.FAILED,
            ObservationStatus.TIMED_OUT,
            ObservationStatus.CANCELLED,
        ],
    )
    def test_invariant_non_data_status_requires_data_none(
        self, status: ObservationStatus
    ) -> None:
        """status in {UNAVAILABLE, FAILED, TIMED_OUT, CANCELLED} requires data is None."""
        error_code = "ERR" if status in (ObservationStatus.FAILED, ObservationStatus.TIMED_OUT) else None
        # Valid with data=None
        res = _make_result(status=status, data=None, error_code=error_code)
        assert res.data is None

        # Invalid with data present
        with pytest.raises(ValueError, match="data must be None"):
            _make_result(status=status, data={"key": "val"}, error_code=error_code)

    def test_invariant_success_requires_data_not_none(self) -> None:
        """status == SUCCESS requires data is not None."""
        with pytest.raises(ValueError, match="data cannot be None when status is SUCCESS"):
            _make_result(status=ObservationStatus.SUCCESS, data=None)

    def test_invariant_success_requires_completeness_one(self) -> None:
        """status == SUCCESS requires quality.completeness == 1.0."""
        with pytest.raises(ValueError, match="quality.completeness must be 1.0"):
            _make_result(
                status=ObservationStatus.SUCCESS,
                data={"cpu": 50.0},
                quality=ObservationQuality(completeness=0.8),
            )

    def test_invariant_success_forbids_error_code(self) -> None:
        """status == SUCCESS requires error_code is None."""
        with pytest.raises(ValueError, match="error_code must be None"):
            _make_result(
                status=ObservationStatus.SUCCESS,
                data={"cpu": 50.0},
                error_code="SOMETHING_WRONG",
            )

    def test_invariant_partial_requires_data_not_none(self) -> None:
        """status == PARTIAL requires data is not None."""
        with pytest.raises(ValueError, match="data cannot be None when status is PARTIAL"):
            _make_result(
                status=ObservationStatus.PARTIAL,
                data=None,
                quality=ObservationQuality(completeness=0.5, missing_fields=("field1",)),
            )

    def test_invariant_partial_completeness_in_range(self) -> None:
        """status == PARTIAL requires completeness in [0.0, 1.0)."""
        with pytest.raises(ValueError, match=r"quality\.completeness must be in \[0\.0, 1\.0\)"):
            _make_result(
                status=ObservationStatus.PARTIAL,
                data={"cpu": 50.0},
                quality=ObservationQuality(completeness=1.0, missing_fields=("field1",)),
            )

    def test_invariant_partial_quality_reasons_required(self) -> None:
        """status == PARTIAL requires missing_fields or notes explaining degradation."""
        with pytest.raises(ValueError, match="quality must specify missing_fields or notes"):
            _make_result(
                status=ObservationStatus.PARTIAL,
                data={"cpu": 50.0},
                quality=ObservationQuality(completeness=0.5, missing_fields=(), notes=None),
            )

        # Valid with missing_fields
        res1 = _make_result(
            status=ObservationStatus.PARTIAL,
            data={"cpu": 50.0},
            quality=ObservationQuality(completeness=0.5, missing_fields=("core_3",)),
        )
        assert res1.status == ObservationStatus.PARTIAL

        # Valid with notes
        res2 = _make_result(
            status=ObservationStatus.PARTIAL,
            data={"cpu": 50.0},
            quality=ObservationQuality(completeness=0.0, notes="First sample has no baseline"),
        )
        assert res2.status == ObservationStatus.PARTIAL

    def test_invariant_failed_requires_error_code(self) -> None:
        """status == FAILED requires a non-empty error_code."""
        with pytest.raises(ValueError, match="error_code is required when status is FAILED"):
            _make_result(status=ObservationStatus.FAILED, data=None, error_code=None)

        with pytest.raises(ValueError, match="error_code is required when status is FAILED"):
            _make_result(status=ObservationStatus.FAILED, data=None, error_code="   ")

    def test_invariant_timed_out_requires_error_code(self) -> None:
        """status == TIMED_OUT requires a non-empty error_code."""
        with pytest.raises(ValueError, match="error_code is required when status is TIMED_OUT"):
            _make_result(status=ObservationStatus.TIMED_OUT, data=None, error_code=None)

    def test_derived_properties(self) -> None:
        """Verify success and is_valid helper properties."""
        res_success = _make_result(status=ObservationStatus.SUCCESS, data="ok")
        assert res_success.success is True
        assert res_success.is_valid() is True

        res_partial = _make_result(
            status=ObservationStatus.PARTIAL,
            data="partial_ok",
            quality=ObservationQuality(completeness=0.5, missing_fields=("f1",)),
        )
        assert res_partial.success is False
        assert res_partial.is_valid() is True

        res_failed = _make_result(
            status=ObservationStatus.FAILED,
            data=None,
            error_code="FAIL",
        )
        assert res_failed.success is False
        assert res_failed.is_valid() is False

        res_unavail = _make_result(
            status=ObservationStatus.UNAVAILABLE,
            data=None,
        )
        assert res_unavail.success is False
        assert res_unavail.is_valid() is False

    def test_immutability(self) -> None:
        """ObservationResult is frozen and cannot be modified."""
        res = _make_result()
        with pytest.raises(AttributeError):
            res.sequence = 99  # type: ignore[misc]
        with pytest.raises(AttributeError):
            res.status = ObservationStatus.FAILED  # type: ignore[misc]
