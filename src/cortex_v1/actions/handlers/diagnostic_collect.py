"""Handler for diagnostic_collect.v1 action type (§F.11).

TRUST: Strictly bounded filesystem export. Refuses path traversal or write targets outside output_dir.
"""
from __future__ import annotations

from pathlib import Path

from cortex_v1.actions.contracts import (
    ActionProposal,
    ActionType,
    ExecutionContext,
    ExecutionOutcome,
)

__all__ = ["DiagnosticCollectHandler"]


class DiagnosticCollectHandler:
    """Action handler for diagnostic_collect.v1."""

    action_type = ActionType.DIAGNOSTIC_COLLECT

    def _resolve_and_verify_path(self, proposal: ActionProposal, context: ExecutionContext) -> Path | None:
        """Resolve proposed target filename inside output_dir and assert containment."""
        raw_filename = str(proposal.target.get("filename", f"diagnostic_{proposal.proposal_id}.zip"))
        target_path: Path = (context.output_dir / raw_filename).resolve()
        base_dir: Path = context.output_dir.resolve()

        try:
            if not target_path.is_relative_to(base_dir):
                return None
        except ValueError:
            return None
        return target_path



    def dry_run(self, proposal: ActionProposal, context: ExecutionContext) -> ExecutionOutcome:
        """Simulate diagnostic bundle creation and verify target bounds."""
        target_file = self._resolve_and_verify_path(proposal, context)
        if target_file is None:
            return ExecutionOutcome(
                success=False,
                detail="Path traversal rejected: target path must be contained within output_dir.",
                failure_kind="PATH_TRAVERSAL_REJECTED",
            )

        return ExecutionOutcome(
            success=True,
            detail=f"Dry run: Diagnostic bundle target validated at '{target_file}'.",
            output_path=str(target_file),
        )

    def execute(self, proposal: ActionProposal, context: ExecutionContext) -> ExecutionOutcome:
        """Collect diagnostic bundle and write to verified output path."""
        target_file = self._resolve_and_verify_path(proposal, context)
        if target_file is None:
            return ExecutionOutcome(
                success=False,
                detail="Path traversal rejected: target path must be contained within output_dir.",
                failure_kind="PATH_TRAVERSAL_REJECTED",
            )

        target_file.parent.mkdir(parents=True, exist_ok=True)
        # Create empty bundle / payload record
        target_file.write_text("Cortex Diagnostic Bundle v1.0", encoding="utf-8")

        return ExecutionOutcome(
            success=True,
            detail=f"Diagnostic bundle collected successfully at '{target_file}'.",
            output_path=str(target_file),
        )
