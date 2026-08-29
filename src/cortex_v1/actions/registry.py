"""Allowlisted action registry (§F.11, P5.13).

TRUST: Closed, explicit registry mapping ActionType enum members to handler implementations.
"""
from __future__ import annotations

from typing import Protocol

from cortex_v1.actions.contracts import (
    ActionProposal,
    ActionType,
    ExecutionContext,
    ExecutionOutcome,
)
from cortex_v1.actions.handlers.diagnostic_collect import DiagnosticCollectHandler
from cortex_v1.actions.handlers.notify import NotifyHandler

__all__ = [
    "ActionHandler",
    "ActionRegistry",
]


class ActionHandler(Protocol):
    """Protocol for action handlers."""

    action_type: ActionType

    def dry_run(self, proposal: ActionProposal, context: ExecutionContext) -> ExecutionOutcome: ...
    def execute(self, proposal: ActionProposal, context: ExecutionContext) -> ExecutionOutcome: ...


class ActionRegistry:
    """Closed registry of permitted action handlers."""

    def __init__(self) -> None:
        self._handlers: dict[ActionType, ActionHandler] = {
            ActionType.NOTIFY: NotifyHandler(),
            ActionType.DIAGNOSTIC_COLLECT: DiagnosticCollectHandler(),
        }

    def has_handler(self, action_type: ActionType) -> bool:
        """Check if an action type has an implemented handler."""
        if not isinstance(action_type, ActionType):
            return False
        return action_type in self._handlers

    def get_handler(self, action_type: ActionType) -> ActionHandler | None:
        """Fetch handler instance for a given ActionType enum member."""
        if not isinstance(action_type, ActionType):
            return None
        return self._handlers.get(action_type)
