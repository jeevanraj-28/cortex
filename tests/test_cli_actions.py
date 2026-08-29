"""Tests for Action CLI commands (§F.14, P5.15)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from cortex_v1.actions.approval import proposal_fingerprint
from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
)
from cortex_v1.cli_commands.actions import actions_cmd
from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ActionsConfig, AppConfiguration
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.repositories.action_repository import ActionRepository
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier


@pytest.fixture
def repo_and_config(tmp_path: Path) -> tuple[ActionRepository, AppConfiguration]:
    conn = sqlite3.connect(tmp_path / "test_cli_actions.db")
    migrator = Migrator()
    migrator.apply(conn, FrozenClock())
    repo = ActionRepository(conn)
    cfg = AppConfiguration(actions=ActionsConfig(enabled=True, output_dir=str(tmp_path / "out")))
    return repo, cfg


@pytest.mark.storage
def test_cli_action_list_empty(capsys: pytest.CaptureFixture[str], repo_and_config: tuple[Any, ...]) -> None:
    """cortex action list displays header even when no actions exist."""
    repo, cfg = repo_and_config
    code = actions_cmd(["list"], repo=repo, config=cfg)
    assert code == 0
    captured = capsys.readouterr().out
    assert "PROPOSAL ID" in captured or "No action proposals" in captured


@pytest.mark.storage
def test_cli_action_show_and_approve(capsys: pytest.CaptureFixture[str], repo_and_config: tuple[Any, ...]) -> None:
    """cortex action show displays details and cortex action approve issues token."""
    repo, cfg = repo_and_config
    prop = ActionProposal(
        proposal_id="prop-cli-01",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "cli-k1"},
        payload={"message": "CLI show test"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    repo.insert_proposal(prop, fingerprint=proposal_fingerprint(prop))

    # Show proposal
    code_show = actions_cmd(["show", "prop-cli-01"], repo=repo, config=cfg)
    assert code_show == 0
    out_show = capsys.readouterr().out
    assert "prop-cli-01" in out_show
    assert "notify.v1" in out_show

    # Approve proposal locally with confirmation flag
    code_appr = actions_cmd(["approve", "prop-cli-01", "--confirm"], repo=repo, config=cfg)
    assert code_appr == 0
    out_appr = capsys.readouterr().out
    assert "Approval Token" in out_appr or "Approved" in out_appr


@pytest.mark.storage
def test_cli_action_approve_without_confirm_flag_fails(capsys: pytest.CaptureFixture[str], repo_and_config: tuple[Any, ...]) -> None:
    """cortex action approve without --confirm is refused."""
    repo, cfg = repo_and_config
    prop = ActionProposal(
        proposal_id="prop-cli-02",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "cli-k2"},
        payload={"message": "Refusal test"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    repo.insert_proposal(prop, fingerprint=proposal_fingerprint(prop))

    code = actions_cmd(["approve", "prop-cli-02"], repo=repo, config=cfg)
    assert code != 0
    err = capsys.readouterr().err
    assert "--confirm" in err or "confirmation" in err.lower()
