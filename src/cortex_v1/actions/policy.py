"""Default-deny policy evaluation engine for actions (§F.11, P5.13).

TRUST: Pure function with zero I/O, zero sockets, zero clock calls.
All dependencies and live state are passed explicitly as arguments.
"""
from __future__ import annotations

from datetime import datetime

from cortex_v1.actions.contracts import (
    ActionProposal,
    LiveStateSnapshot,
    PolicyDecision,
    PolicyReason,
)
from cortex_v1.actions.registry import ActionRegistry
from cortex_v1.core.configuration import ActionsConfig
from cortex_v1.core.storage.timeformat import format_utc
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import RiskTier

__all__ = ["evaluate_policy"]

_BAND_STRENGTH = {
    ConfidenceBand.NONE: 0,
    ConfidenceBand.LOW: 1,
    ConfidenceBand.MEDIUM: 2,
    ConfidenceBand.HIGH: 3,
}

_MIN_BAND_FOR_TIER = {
    RiskTier.INVESTIGATE: ConfidenceBand.LOW,
    RiskTier.SAFE_DIAGNOSTIC: ConfidenceBand.MEDIUM,
    RiskTier.REVERSIBLE_CHANGE: ConfidenceBand.HIGH,
    RiskTier.DESTRUCTIVE: ConfidenceBand.HIGH,
}


def evaluate_policy(
    proposal: ActionProposal,
    *,
    config: ActionsConfig,
    live_state: LiveStateSnapshot,
    now_utc: datetime,
    registry: ActionRegistry | None = None,
) -> PolicyDecision:
    """Evaluate an ActionProposal against structural default-deny policy (§F.11).

    Pure function: no network, no filesystem, no system clock calls.
    """
    eval_ts = format_utc(now_utc)
    reg = registry or ActionRegistry()

    # 1. Global killswitch check
    if not config.enabled:
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.POLICY_DISABLED,
            detail="Action execution is disabled in configuration.",
            evaluated_at_utc=eval_ts,
        )

    # 2. Handler implementation check
    if not reg.has_handler(proposal.action_type):
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.NO_HANDLER,
            detail=f"No safe handler registered for action type '{proposal.action_type.value}'.",
            evaluated_at_utc=eval_ts,
        )

    # 3. Permitted risk tiers check
    if proposal.risk_tier.value not in config.permitted_risk_tiers:
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.RISK_TIER_NOT_PERMITTED,
            detail=f"Risk tier '{proposal.risk_tier.value}' is not permitted by configuration.",
            evaluated_at_utc=eval_ts,
        )

    # 4. Minimum evidence confidence gating
    min_required_band = _MIN_BAND_FOR_TIER.get(proposal.risk_tier, ConfidenceBand.HIGH)
    if _BAND_STRENGTH[proposal.evidence_band] < _BAND_STRENGTH[min_required_band]:
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.INSUFFICIENT_EVIDENCE,
            detail=(
                f"Evidence confidence band '{proposal.evidence_band.value}' is insufficient "
                f"for risk tier '{proposal.risk_tier.value}' (requires at least '{min_required_band.value}')."
            ),
            evaluated_at_utc=eval_ts,
        )

    # 5. Actor allowlist check
    if proposal.actor not in config.actor_allowlist:
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.ACTOR_NOT_ALLOWED,
            detail=f"Actor '{proposal.actor}' is not permitted in actor_allowlist.",
            evaluated_at_utc=eval_ts,
        )

    # 6. Live privilege check
    if not live_state.privilege_ok_for(proposal.action_type):
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.INSUFFICIENT_PRIVILEGE,
            detail=f"Insufficient runtime privileges to perform '{proposal.action_type.value}'.",
            evaluated_at_utc=eval_ts,
        )

    # 7. Target cooldown check
    if live_state.in_cooldown(proposal.action_type, proposal.target_key, now_utc):
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.COOLDOWN_ACTIVE,
            detail=f"Target '{proposal.target_key}' is in active cooldown for '{proposal.action_type.value}'.",
            evaluated_at_utc=eval_ts,
        )

    # 8. Rate limit check
    if live_state.rate_budget_remaining(proposal.action_type, now_utc) <= 0:
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.RATE_LIMITED,
            detail=f"Rate limit exceeded for action type '{proposal.action_type.value}'.",
            evaluated_at_utc=eval_ts,
        )

    # 9. Dry run requirement check
    if proposal.risk_tier is not RiskTier.INVESTIGATE and not proposal.dry_run_completed:
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.DRY_RUN_REQUIRED,
            detail=f"Action tier '{proposal.risk_tier.value}' requires a successful dry-run prior to execution.",
            evaluated_at_utc=eval_ts,
        )

    # 10. Target resolution check
    if not live_state.target_resolves(proposal.target):
        return PolicyDecision(
            allowed=False,
            reason=PolicyReason.TARGET_NOT_RESOLVABLE,
            detail=f"Proposed target '{proposal.target_key}' does not resolve to a valid live resource.",
            evaluated_at_utc=eval_ts,
        )

    # All structural checks passed
    return PolicyDecision(
        allowed=True,
        reason=PolicyReason.ALLOWED,
        detail="Action proposal permitted by policy.",
        evaluated_at_utc=eval_ts,
    )
