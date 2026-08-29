"""Action executor running 5-check validation before dispatch (§F.12.2).

TRUST: Enforces pre-execution revalidation before dispatching to safe handlers.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from cortex_v1.actions.approval import (
    Approval,
    validate_pre_execution,
)
from cortex_v1.actions.contracts import (
    ActionProposal,
    ExecutionContext,
    ExecutionOutcome,
    LiveStateSnapshot,
)
from cortex_v1.actions.registry import ActionRegistry
from cortex_v1.core.configuration import ActionsConfig

__all__ = ["ActionExecutor"]


class ActionExecutor:
    """Coordinates 5-check validation and execution dispatch for action proposals."""

    def __init__(
        self,
        config: ActionsConfig,
        registry: ActionRegistry | None = None,
    ) -> None:
        self._config = config
        self._registry = registry or ActionRegistry()

    def execute_action(
        self,
        proposal: ActionProposal,
        approval: Approval | None,
        provided_token: str,
        live_state: LiveStateSnapshot,
        now_utc: datetime,
    ) -> ExecutionOutcome:
        """Validate pre-execution requirements and dispatch to registered safe handler."""
        valid, failure_reason = validate_pre_execution(
            proposal,
            approval=approval,
            provided_token=provided_token,
            config=self._config,
            live_state=live_state,
            now_utc=now_utc,
        )
        if not valid:
            return ExecutionOutcome(
                success=False,
                detail=f"Pre-execution validation failed: {failure_reason}",
                failure_kind=failure_reason,
            )

        handler = self._registry.get_handler(proposal.action_type)
        if handler is None:
            return ExecutionOutcome(
                success=False,
                detail=f"No safe handler registered for action type '{proposal.action_type.value}'.",
                failure_kind="NO_HANDLER",
            )

        context = ExecutionContext(output_dir=Path(self._config.output_dir))
        return handler.execute(proposal, context=context)
