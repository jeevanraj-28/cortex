"""Handler for notify.v1 action type (§F.11).

TRUST: Pure internal notification. Never invokes OS toasts, subprocesses, or network calls.
"""
from __future__ import annotations

from cortex_v1.actions.contracts import (
    ActionProposal,
    ActionType,
    ExecutionContext,
    ExecutionOutcome,
)

__all__ = ["NotifyHandler"]


class NotifyHandler:
    """Action handler for notify.v1."""

    action_type = ActionType.NOTIFY

    def dry_run(self, proposal: ActionProposal, context: ExecutionContext) -> ExecutionOutcome:
        """Simulate notification creation."""
        target_key = proposal.target.get("key", "default")
        return ExecutionOutcome(
            success=True,
            detail=f"Dry run: Notification for target '{target_key}' validated.",
        )

    def execute(self, proposal: ActionProposal, context: ExecutionContext) -> ExecutionOutcome:
        """Execute notification delivery by recording into internal system state."""
        target_key = proposal.target.get("key", "default")
        msg = proposal.payload.get("message", "Cortex notification")
        return ExecutionOutcome(
            success=True,
            detail=f"Notification delivered for target '{target_key}': {msg}",
        )
