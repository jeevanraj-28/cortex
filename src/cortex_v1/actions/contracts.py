"""Action domain contracts, enums, and protocols (§F.11, P5.13).

TRUST: Fully trusted domain contracts defining proposals, origins, policy decisions, and execution contexts.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier

__all__ = [
    "ActionType",
    "ActionOrigin",
    "PolicyReason",
    "ExecutionContext",
    "ExecutionOutcome",
    "LiveStateSnapshot",
    "ActionProposal",
    "PolicyDecision",
]


class ActionType(str, Enum):
    """Closed action types registry (§F.11)."""

    NOTIFY = "notify.v1"                          # IMPLEMENTED, non-mutating
    DIAGNOSTIC_COLLECT = "diagnostic_collect.v1"  # IMPLEMENTED, non-mutating
    PROCESS_TERMINATE = "process.terminate.v1"    # DECLARED, NO HANDLER
    SERVICE_RESTART = "service.restart.v1"        # DECLARED, NO HANDLER
    CONFIG_WRITE = "config.write.v1"              # DECLARED, NO HANDLER
    FILE_DELETE = "file.delete.v1"                # DECLARED, NO HANDLER
    CACHE_CLEAR = "cache.clear.v1"                # DECLARED, NO HANDLER


class ActionOrigin(str, Enum):
    """Origin source of an action proposal (§F.11)."""

    DETERMINISTIC_POLICY = "deterministic_policy"  # the ONLY permitted value in Phase 5
    MODEL = "model"                                # exists so it can be REJECTED
    USER = "user"                                  # exists so it can be REJECTED in Phase 5


class PolicyReason(str, Enum):
    """Standardized reasons for policy evaluation outcome (§F.11)."""

    ALLOWED = "allowed"
    POLICY_DISABLED = "policy_disabled"
    NO_HANDLER = "no_handler"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    ACTOR_NOT_ALLOWED = "actor_not_allowed"
    INSUFFICIENT_PRIVILEGE = "insufficient_privilege"
    COOLDOWN_ACTIVE = "cooldown_active"
    RATE_LIMITED = "rate_limited"
    DRY_RUN_REQUIRED = "dry_run_required"
    TARGET_NOT_RESOLVABLE = "target_not_resolvable"
    RISK_TIER_NOT_PERMITTED = "risk_tier_not_permitted"


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    """Context provided to action handlers during execution."""

    output_dir: Path


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    """Outcome returned by an action handler after dry-run or execution."""

    success: bool
    detail: str
    failure_kind: str | None = None
    failure_detail_template_id: str | None = None
    output_path: str | None = None


class LiveStateSnapshot(Protocol):
    """Protocol for checking live system state during policy evaluation and pre-execution."""

    def privilege_ok_for(self, action_type: ActionType) -> bool: ...
    def in_cooldown(self, action_type: ActionType, target_key: str, now_utc: datetime) -> bool: ...
    def rate_budget_remaining(self, action_type: ActionType, now_utc: datetime) -> int: ...
    def target_resolves(self, target: dict[str, Any]) -> bool: ...


@dataclass(frozen=True, slots=True)
class ActionProposal:
    """Immutable action proposal domain model (§F.11)."""

    proposal_id: str
    created_at_utc: str
    action_type: ActionType
    origin: ActionOrigin
    risk_tier: RiskTier
    reversibility: Reversibility
    actor: str
    target: dict[str, Any]
    payload: dict[str, Any]
    evidence_ids: tuple[str, ...]
    evidence_band: ConfidenceBand
    dry_run_completed: bool

    def __post_init__(self) -> None:
        if self.origin is not ActionOrigin.DETERMINISTIC_POLICY:
            raise ValueError(
                f"ActionProposal rejected: origin '{self.origin}' is not permitted. "
                f"Only '{ActionOrigin.DETERMINISTIC_POLICY.value}' is allowed."
            )
        if len(self.created_at_utc) != 27:
            raise ValueError(f"created_at_utc must be exactly 27 chars, got {len(self.created_at_utc)}")

    @property
    def target_key(self) -> str:
        """Derive a stable target key for cooldown and rate limiting."""
        key_val = self.target.get("key") or self.target.get("filename") or str(self.target.get("pid", ""))
        return f"{self.target.get('kind', 'generic')}:{key_val}"

    def as_payload(self) -> dict[str, Any]:
        """Produce canonical dictionary for deterministic fingerprint hashing."""
        return {
            "proposal_id": self.proposal_id,
            "action_type": self.action_type.value,
            "risk_tier": self.risk_tier.value,
            "reversibility": self.reversibility.value,
            "actor": self.actor,
            "target": self.target,
            "payload": self.payload,
            "evidence_ids": list(self.evidence_ids),
            "evidence_band": self.evidence_band.value,
            "dry_run_completed": self.dry_run_completed,
        }


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """Result of evaluating an ActionProposal against default-deny policy (§F.11)."""

    allowed: bool
    reason: PolicyReason
    detail: str
    evaluated_at_utc: str
