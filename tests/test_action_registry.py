"""Tests for ActionRegistry and safe action handlers (§F.11, P5.13)."""
from __future__ import annotations

from pathlib import Path

import pytest

from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
    ExecutionContext,
)
from cortex_v1.actions.handlers.diagnostic_collect import DiagnosticCollectHandler
from cortex_v1.actions.handlers.notify import NotifyHandler
from cortex_v1.actions.registry import ActionRegistry
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier


@pytest.mark.reasoning
def test_registry_contains_only_two_handlers() -> None:
    """ActionRegistry contains handlers for notify.v1 and diagnostic_collect.v1 only."""
    registry = ActionRegistry()
    assert registry.has_handler(ActionType.NOTIFY) is True
    assert registry.has_handler(ActionType.DIAGNOSTIC_COLLECT) is True

    # Mutating / unhandled actions
    for unhandled in (
        ActionType.PROCESS_TERMINATE,
        ActionType.SERVICE_RESTART,
        ActionType.CONFIG_WRITE,
        ActionType.FILE_DELETE,
        ActionType.CACHE_CLEAR,
    ):
        assert registry.has_handler(unhandled) is False
        assert registry.get_handler(unhandled) is None


@pytest.mark.reasoning
def test_notify_handler_execution_produces_valid_outcome() -> None:
    """NotifyHandler executes without starting external processes."""
    handler = NotifyHandler()
    proposal = ActionProposal(
        proposal_id="prop-001",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "notif-1"},
        payload={"message": "System check complete"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    context = ExecutionContext(output_dir=Path("var/action_output"))
    outcome = handler.execute(proposal, context=context)

    assert outcome.success is True
    assert "notif-1" in outcome.detail or "notification" in outcome.detail.lower()


@pytest.mark.reasoning
def test_diagnostic_collect_handler_refuses_path_traversal(tmp_path: Path) -> None:
    """DiagnosticCollectHandler refuses output targets outside output_dir."""
    handler = DiagnosticCollectHandler()
    out_dir = tmp_path / "action_out"
    out_dir.mkdir(parents=True, exist_ok=True)

    proposal_traversal = ActionProposal(
        proposal_id="prop-002",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.DIAGNOSTIC_COLLECT,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.SAFE_DIAGNOSTIC,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "export_bundle", "filename": "../../../escaped.zip"},
        payload={"window_start": "2026-08-29T06:00:00.000000Z", "window_end": "2026-08-29T07:00:00.000000Z"},
        evidence_ids=("ev-001", "ev-002"),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=True,
    )
    context = ExecutionContext(output_dir=out_dir)

    outcome = handler.execute(proposal_traversal, context=context)
    assert outcome.success is False
    assert "traversal" in outcome.detail.lower() or "outside" in outcome.detail.lower() or "escaped" in outcome.detail.lower()
