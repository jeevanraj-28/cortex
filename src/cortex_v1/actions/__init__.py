"""Actions package — controlled, default-deny remediation boundary (§F.11, §F.12).

TRUST: Controlled actions boundary with structural default-deny policy engine.
"""

from __future__ import annotations

from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
    ExecutionContext,
    ExecutionOutcome,
    LiveStateSnapshot,
    PolicyDecision,
    PolicyReason,
)
from cortex_v1.actions.handlers.diagnostic_collect import DiagnosticCollectHandler
from cortex_v1.actions.handlers.notify import NotifyHandler
from cortex_v1.actions.policy import evaluate_policy
from cortex_v1.actions.registry import ActionHandler, ActionRegistry

__all__ = [
    "ActionHandler",
    "ActionOrigin",
    "ActionProposal",
    "ActionRegistry",
    "ActionType",
    "DiagnosticCollectHandler",
    "ExecutionContext",
    "ExecutionOutcome",
    "LiveStateSnapshot",
    "NotifyHandler",
    "PolicyDecision",
    "PolicyReason",
    "evaluate_policy",
]
