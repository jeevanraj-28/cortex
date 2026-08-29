"""Tests for action domain contracts and default-deny policy engine (§F.11, P5.13)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
    LiveStateSnapshot,
    PolicyReason,
)
from cortex_v1.actions.policy import evaluate_policy
from cortex_v1.core.configuration import ActionsConfig
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier


class DummyLiveState(LiveStateSnapshot):
    """Configurable live state snapshot test double."""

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


def _make_proposal(
    *,
    proposal_id: str = "prop-001",
    action_type: ActionType = ActionType.NOTIFY,
    origin: ActionOrigin = ActionOrigin.DETERMINISTIC_POLICY,
    risk_tier: RiskTier = RiskTier.INVESTIGATE,
    reversibility: Reversibility = Reversibility.NO_CHANGE,
    actor: str = "local_operator",
    target: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
    evidence_ids: tuple[str, ...] = ("ev-001",),
    evidence_band: ConfidenceBand = ConfidenceBand.HIGH,
    dry_run_completed: bool = False,
) -> ActionProposal:
    return ActionProposal(
        proposal_id=proposal_id,
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=action_type,
        origin=origin,
        risk_tier=risk_tier,
        reversibility=reversibility,
        actor=actor,
        target=target or {"kind": "notification", "key": "notif-1"},
        payload=payload or {"message": "Test notification"},
        evidence_ids=evidence_ids,
        evidence_band=evidence_band,
        dry_run_completed=dry_run_completed,
    )


@pytest.mark.reasoning
def test_action_proposal_rejects_model_origin() -> None:
    """ActionProposal.__post_init__ raises ValueError if origin is MODEL."""
    with pytest.raises(ValueError, match="origin"):
        _make_proposal(origin=ActionOrigin.MODEL)


@pytest.mark.reasoning
def test_action_proposal_rejects_user_origin() -> None:
    """ActionProposal.__post_init__ raises ValueError if origin is USER in Phase 5."""
    with pytest.raises(ValueError, match="origin"):
        _make_proposal(origin=ActionOrigin.USER)


@pytest.mark.reasoning
def test_action_proposal_accepts_deterministic_policy_origin() -> None:
    """ActionProposal succeeds when origin is DETERMINISTIC_POLICY."""
    prop = _make_proposal(origin=ActionOrigin.DETERMINISTIC_POLICY)
    assert prop.origin == ActionOrigin.DETERMINISTIC_POLICY
    assert prop.proposal_id == "prop-001"


@pytest.mark.reasoning
def test_policy_evaluation_allowed_when_all_conditions_met() -> None:
    """evaluate_policy returns ALLOWED when all 10 checks pass."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState()
    prop = _make_proposal(action_type=ActionType.NOTIFY, risk_tier=RiskTier.INVESTIGATE)
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is True
    assert decision.reason == PolicyReason.ALLOWED


@pytest.mark.reasoning
def test_policy_evaluation_disabled_when_config_enabled_false() -> None:
    """evaluate_policy returns POLICY_DISABLED when config.enabled is False."""
    cfg = ActionsConfig(enabled=False)
    state = DummyLiveState()
    prop = _make_proposal()
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.POLICY_DISABLED


@pytest.mark.reasoning
def test_policy_evaluation_no_handler_for_unimplemented_action() -> None:
    """evaluate_policy returns NO_HANDLER for action types without handlers."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState()
    prop = _make_proposal(action_type=ActionType.PROCESS_TERMINATE)
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.NO_HANDLER


@pytest.mark.reasoning
def test_policy_evaluation_risk_tier_not_permitted() -> None:
    """evaluate_policy returns RISK_TIER_NOT_PERMITTED when risk tier not in permitted_risk_tiers."""
    cfg = ActionsConfig(enabled=True, permitted_risk_tiers=("investigate",))
    state = DummyLiveState()
    prop = _make_proposal(risk_tier=RiskTier.SAFE_DIAGNOSTIC, dry_run_completed=True)
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.RISK_TIER_NOT_PERMITTED


@pytest.mark.reasoning
def test_policy_evaluation_insufficient_evidence_band() -> None:
    """evaluate_policy returns INSUFFICIENT_EVIDENCE when confidence band is below minimum."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState()
    prop = _make_proposal(evidence_band=ConfidenceBand.NONE)
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.INSUFFICIENT_EVIDENCE


@pytest.mark.reasoning
def test_policy_evaluation_actor_not_allowed() -> None:
    """evaluate_policy returns ACTOR_NOT_ALLOWED when actor is not in actor_allowlist."""
    cfg = ActionsConfig(enabled=True, actor_allowlist=("local_operator",))
    state = DummyLiveState()
    prop = _make_proposal(actor="unauthorized_actor")
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.ACTOR_NOT_ALLOWED


@pytest.mark.reasoning
def test_policy_evaluation_insufficient_privilege() -> None:
    """evaluate_policy returns INSUFFICIENT_PRIVILEGE when live state indicates privilege insufficient."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState(privilege_ok=False)
    prop = _make_proposal()
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.INSUFFICIENT_PRIVILEGE


@pytest.mark.reasoning
def test_policy_evaluation_cooldown_active() -> None:
    """evaluate_policy returns COOLDOWN_ACTIVE when target is in active cooldown."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState(in_cooldown_val=True)
    prop = _make_proposal()
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.COOLDOWN_ACTIVE


@pytest.mark.reasoning
def test_policy_evaluation_rate_limited() -> None:
    """evaluate_policy returns RATE_LIMITED when rate budget is 0."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState(rate_budget=0)
    prop = _make_proposal()
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.RATE_LIMITED


@pytest.mark.reasoning
def test_policy_evaluation_dry_run_required() -> None:
    """evaluate_policy returns DRY_RUN_REQUIRED when risk tier is not INVESTIGATE and dry run not completed."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState()
    prop = _make_proposal(
        action_type=ActionType.DIAGNOSTIC_COLLECT,
        risk_tier=RiskTier.SAFE_DIAGNOSTIC,
        dry_run_completed=False,
    )
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.DRY_RUN_REQUIRED


@pytest.mark.reasoning
def test_policy_evaluation_target_not_resolvable() -> None:
    """evaluate_policy returns TARGET_NOT_RESOLVABLE when target cannot be resolved."""
    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState(target_resolves_val=False)
    prop = _make_proposal()
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is False
    assert decision.reason == PolicyReason.TARGET_NOT_RESOLVABLE


@pytest.mark.reasoning
def test_evaluate_policy_is_pure_function_zero_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """evaluate_policy performs zero socket or filesystem I/O."""
    import socket

    def _forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("I/O attempted inside pure evaluate_policy function")

    monkeypatch.setattr(socket, "socket", _forbidden)

    cfg = ActionsConfig(enabled=True)
    state = DummyLiveState()
    prop = _make_proposal()
    now = datetime(2026, 8, 29, 7, 30, 0, tzinfo=UTC)

    decision = evaluate_policy(prop, config=cfg, live_state=state, now_utc=now)
    assert decision.allowed is True
