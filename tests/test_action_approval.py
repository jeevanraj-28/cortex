"""Tests for Action approval issuance and 5-check pre-execution validation (§F.12.1, §F.12.2, P5.14)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from cortex_v1.actions.approval import (
    Approval,
    issue_approval,
    proposal_fingerprint,
    validate_pre_execution,
)
from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
    LiveStateSnapshot,
)
from cortex_v1.core.configuration import ActionsConfig
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier


class MockLiveState(LiveStateSnapshot):
    """Live state test double for validation tests."""

    def __init__(
        self,
        *,
        privilege_ok: bool = True,
        in_cooldown_val: bool = False,
        rate_budget: int = 5,
        target_resolves_val: bool = True,
    ) -> None:
        self._privilege_ok = privilege_ok
        self._in_cooldown_val = in_cooldown_val
        self._rate_budget = rate_budget
        self._target_resolves_val = target_resolves_val

    def privilege_ok_for(self, action_type: ActionType) -> bool:
        return self._privilege_ok

    def in_cooldown(self, action_type: ActionType, target_key: str, now_utc: datetime) -> bool:
        return self._in_cooldown_val

    def rate_budget_remaining(self, action_type: ActionType, now_utc: datetime) -> int:
        return self._rate_budget

    def target_resolves(self, target: dict[str, Any]) -> bool:
        return self._target_resolves_val


def _make_sample_proposal(
    *,
    proposal_id: str = "prop-100",
    action_type: ActionType = ActionType.NOTIFY,
    dry_run_completed: bool = False,
    payload: dict[str, Any] | None = None,
) -> ActionProposal:
    return ActionProposal(
        proposal_id=proposal_id,
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=action_type,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "notif-100"},
        payload=payload or {"message": "Approval test"},
        evidence_ids=("ev-001", "ev-002"),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=dry_run_completed,
    )



@pytest.mark.reasoning
def test_proposal_fingerprint_is_deterministic_sha256() -> None:
    """proposal_fingerprint produces stable 64-char hex sha256 hash."""
    prop1 = _make_sample_proposal()
    prop2 = _make_sample_proposal()

    fp1 = proposal_fingerprint(prop1)
    fp2 = proposal_fingerprint(prop2)

    assert len(fp1) == 64
    assert fp1 == fp2


@pytest.mark.reasoning
def test_issue_approval_generates_expiring_token() -> None:
    """issue_approval generates single-use Approval with valid timestamps and token."""
    prop = _make_sample_proposal()
    now = datetime(2026, 8, 29, 7, 0, 0, tzinfo=UTC)

    appr = issue_approval(
        prop,
        approver_identity="local_operator",
        ttl_seconds=300,
        now_utc=now,
    )

    assert appr.proposal_id == prop.proposal_id
    assert appr.fingerprint == proposal_fingerprint(prop)
    assert appr.approver_identity == "local_operator"
    assert len(appr.token) > 0
    assert appr.issued_at_utc == "2026-08-29T07:00:00.000000Z"
    assert appr.expires_at_utc == "2026-08-29T07:05:00.000000Z"
    assert appr.consumed_at_utc is None


@pytest.mark.reasoning
def test_validation_check_1_approval_not_found() -> None:
    """Check 1: Token mismatch returns APPROVAL_NOT_FOUND."""
    prop = _make_sample_proposal()
    now = datetime(2026, 8, 29, 7, 1, 0, tzinfo=UTC)
    appr = issue_approval(prop, approver_identity="local_operator", now_utc=now)
    cfg = ActionsConfig(enabled=True)
    state = MockLiveState()

    valid, reason = validate_pre_execution(
        prop,
        approval=appr,
        provided_token="wrong-token",
        config=cfg,
        live_state=state,
        now_utc=now,
    )
    assert valid is False
    assert reason == "APPROVAL_NOT_FOUND"


@pytest.mark.reasoning
def test_validation_check_2_approval_consumed() -> None:
    """Check 2: Already-consumed approval returns APPROVAL_CONSUMED."""
    prop = _make_sample_proposal()
    now = datetime(2026, 8, 29, 7, 1, 0, tzinfo=UTC)
    appr = issue_approval(prop, approver_identity="local_operator", now_utc=now)
    # Simulate already consumed
    appr_consumed = Approval(
        approval_id=appr.approval_id,
        proposal_id=appr.proposal_id,
        fingerprint=appr.fingerprint,
        approver_identity=appr.approver_identity,
        token=appr.token,
        issued_at_utc=appr.issued_at_utc,
        expires_at_utc=appr.expires_at_utc,
        consumed_at_utc="2026-08-29T07:02:00.000000Z",
    )
    cfg = ActionsConfig(enabled=True)
    state = MockLiveState()

    valid, reason = validate_pre_execution(
        prop,
        approval=appr_consumed,
        provided_token=appr.token,
        config=cfg,
        live_state=state,
        now_utc=now,
    )
    assert valid is False
    assert reason == "APPROVAL_CONSUMED"


@pytest.mark.reasoning
def test_validation_check_3_approval_expired() -> None:
    """Check 3: Past expiration time returns APPROVAL_EXPIRED."""
    prop = _make_sample_proposal()
    issued_at = datetime(2026, 8, 29, 7, 0, 0, tzinfo=UTC)
    appr = issue_approval(prop, approver_identity="local_operator", ttl_seconds=300, now_utc=issued_at)
    cfg = ActionsConfig(enabled=True)
    state = MockLiveState()

    # Evaluated at +301s (after expiry)
    now_expired = datetime(2026, 8, 29, 7, 5, 1, tzinfo=UTC)

    valid, reason = validate_pre_execution(
        prop,
        approval=appr,
        provided_token=appr.token,
        config=cfg,
        live_state=state,
        now_utc=now_expired,
    )
    assert valid is False
    assert reason == "APPROVAL_EXPIRED"


@pytest.mark.reasoning
def test_validation_check_4_fingerprint_mismatch() -> None:
    """Check 4: Modified proposal payload returns APPROVAL_FINGERPRINT_MISMATCH."""
    prop = _make_sample_proposal(payload={"param": "original"})
    now = datetime(2026, 8, 29, 7, 1, 0, tzinfo=UTC)
    appr = issue_approval(prop, approver_identity="local_operator", now_utc=now)

    # Current proposal has altered payload
    altered_prop = _make_sample_proposal(payload={"param": "tampered"})
    cfg = ActionsConfig(enabled=True)
    state = MockLiveState()

    valid, reason = validate_pre_execution(
        altered_prop,
        approval=appr,
        provided_token=appr.token,
        config=cfg,
        live_state=state,
        now_utc=now,
    )
    assert valid is False
    assert reason == "APPROVAL_FINGERPRINT_MISMATCH"


@pytest.mark.reasoning
def test_validation_check_5_authorization_void() -> None:
    """Check 5: World state change (e.g. target no longer resolves) returns AUTHORIZATION_VOID."""
    prop = _make_sample_proposal()
    now = datetime(2026, 8, 29, 7, 1, 0, tzinfo=UTC)
    appr = issue_approval(prop, approver_identity="local_operator", now_utc=now)

    # Live state change: target no longer resolves
    state_changed = MockLiveState(target_resolves_val=False)
    cfg = ActionsConfig(enabled=True)

    valid, reason = validate_pre_execution(
        prop,
        approval=appr,
        provided_token=appr.token,
        config=cfg,
        live_state=state_changed,
        now_utc=now,
    )
    assert valid is False
    assert reason == "AUTHORIZATION_VOID"


@pytest.mark.reasoning
def test_validation_all_5_checks_pass() -> None:
    """When all 5 checks pass, validate_pre_execution returns (True, None)."""
    prop = _make_sample_proposal()
    now = datetime(2026, 8, 29, 7, 1, 0, tzinfo=UTC)
    appr = issue_approval(prop, approver_identity="local_operator", now_utc=now)
    cfg = ActionsConfig(enabled=True)
    state = MockLiveState()

    valid, reason = validate_pre_execution(
        prop,
        approval=appr,
        provided_token=appr.token,
        config=cfg,
        live_state=state,
        now_utc=now,
    )
    assert valid is True
    assert reason is None
