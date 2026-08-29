"""Tests for Action HTTP API endpoints (§F.13.4, §F.14, ADR-033, P5.15)."""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from cortex_v1.actions.approval import (
    issue_approval,
    proposal_fingerprint,
)
from cortex_v1.actions.audit import (
    GENESIS_HASH,
    ActionAuditEntry,
    calculate_entry_hash,
)
from cortex_v1.actions.contracts import (
    ActionOrigin,
    ActionProposal,
    ActionType,
)
from cortex_v1.api.action_handlers import ActionHandlers
from cortex_v1.core.clock import FrozenClock
from cortex_v1.core.configuration import ActionsConfig
from cortex_v1.core.storage.migrator import Migrator
from cortex_v1.core.storage.repositories.action_repository import ActionRepository
from cortex_v1.presentation.epistemics import ConfidenceBand
from cortex_v1.recommendations.contracts import Reversibility, RiskTier


@pytest.fixture
def test_setup(tmp_path: Path) -> tuple[ActionRepository, ActionHandlers, ActionsConfig, str]:
    conn = sqlite3.connect(tmp_path / "test_api_actions.db")
    migrator = Migrator()
    migrator.apply(conn, FrozenClock())
    repo = ActionRepository(conn)
    cfg = ActionsConfig(enabled=True, allow_api_approval=False)
    auth_secret = "secret-token-key"
    handlers = ActionHandlers(
        repository=repo,
        config=cfg,
        local_secret=auth_secret,
        live_state=None,
    )
    return repo, handlers, cfg, auth_secret


@pytest.mark.api
def test_action_preview_works_when_actions_disabled(test_setup: tuple[Any, ...]) -> None:
    """POST /v1/actions/preview returns denial reason when actions are disabled (§F.14)."""
    repo, handlers, cfg, secret = test_setup
    disabled_cfg = ActionsConfig(enabled=False)
    disabled_handlers = ActionHandlers(repository=repo, config=disabled_cfg, local_secret=secret)

    body = {
        "action_type": "notify.v1",
        "risk_tier": "investigate",
        "actor": "local_operator",
        "target": {"kind": "notification", "key": "notif-preview"},
        "payload": {"message": "Preview test"},
        "evidence_ids": ["ev-001"],
        "evidence_band": "high",
    }
    body_bytes = json.dumps(body).encode("utf-8")
    status, ct, res_bytes = disabled_handlers.handle_preview(body_bytes, headers={"Content-Type": "application/json"})
    assert status == 200
    data = json.loads(res_bytes.decode("utf-8"))["data"]
    assert data["decision"]["allowed"] is False
    assert data["decision"]["reason"] == "policy_disabled"
    assert data["proposal"]["action_type"] == "notify.v1"


@pytest.mark.api
def test_action_approve_endpoint_refuses_when_api_approval_disabled(test_setup: tuple[Any, ...]) -> None:
    """POST /v1/actions/{id}/approve returns 403 when allow_api_approval is false (ADR-033)."""
    repo, handlers, cfg, secret = test_setup
    prop = ActionProposal(
        proposal_id="prop-appr-01",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "k1"},
        payload={"msg": "hello"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    repo.insert_proposal(prop, fingerprint=proposal_fingerprint(prop))

    status, ct, res_bytes = handlers.handle_approve("prop-appr-01", headers={})
    assert status == 403
    data = json.loads(res_bytes.decode("utf-8"))
    assert "approval_requires_local_confirmation" in data["title"] or "local" in data["detail"].lower()


@pytest.mark.api
def test_action_approve_endpoint_accepts_when_api_approval_and_hmac_valid(tmp_path: Path) -> None:
    """POST /v1/actions/{id}/approve accepts when allow_api_approval is true and HMAC header is valid (ADR-033)."""
    conn = sqlite3.connect(tmp_path / "test_api_actions_hmac.db")
    migrator = Migrator()
    migrator.apply(conn, FrozenClock())
    repo = ActionRepository(conn)
    cfg = ActionsConfig(enabled=True, allow_api_approval=True)
    secret = "local-secret-token"
    handlers = ActionHandlers(repository=repo, config=cfg, local_secret=secret)

    prop = ActionProposal(
        proposal_id="prop-appr-02",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "k2"},
        payload={"msg": "approved msg"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    fp = proposal_fingerprint(prop)
    repo.insert_proposal(prop, fingerprint=fp)

    hmac_signature = hmac.new(secret.encode("utf-8"), fp.encode("utf-8"), hashlib.sha256).hexdigest()

    status, ct, res_bytes = handlers.handle_approve(
        "prop-appr-02",
        headers={"X-Cortex-Approval-Confirm": hmac_signature},
    )
    assert status == 200
    data = json.loads(res_bytes.decode("utf-8"))["data"]
    assert "token" in data
    assert data["proposal_id"] == "prop-appr-02"


@pytest.mark.api
def test_action_execute_endpoint_validates_and_executes(tmp_path: Path) -> None:
    """POST /v1/actions/{id}/execute runs 5 checks and executes handler (§F.14)."""
    conn = sqlite3.connect(tmp_path / "test_api_actions_exec.db")
    migrator = Migrator()
    migrator.apply(conn, FrozenClock())
    repo = ActionRepository(conn)
    cfg = ActionsConfig(enabled=True, output_dir=str(tmp_path / "out"))
    clock = FrozenClock()
    handlers = ActionHandlers(repository=repo, config=cfg, local_secret="secret", clock=clock)

    prop = ActionProposal(
        proposal_id="prop-exec-01",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "k3"},
        payload={"message": "Execute test msg"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    fp = proposal_fingerprint(prop)
    repo.insert_proposal(prop, fingerprint=fp)

    appr = issue_approval(prop, approver_identity="local_operator", now_utc=clock.now_utc())
    repo.insert_approval(appr)

    # 1. Execute without token -> 409
    status_no_token, _, res_no_token = handlers.handle_execute("prop-exec-01", body_bytes=b"{}", headers={})
    assert status_no_token == 409

    # 2. Execute with valid token -> 200
    status_valid, _, res_valid = handlers.handle_execute(
        "prop-exec-01",
        body_bytes=b"{}",
        headers={"X-Cortex-Approval-Token": appr.token},
    )
    assert status_valid == 200
    data = json.loads(res_valid.decode("utf-8"))["data"]
    assert data["outcome"] == "SUCCESS"


@pytest.mark.api
def test_action_get_endpoint_returns_audit_trail_and_chain_verification(test_setup: tuple[Any, ...]) -> None:
    """GET /v1/actions/{id} returns proposal details and hash chain verification."""
    repo, handlers, cfg, secret = test_setup
    prop = ActionProposal(
        proposal_id="prop-audit-01",
        created_at_utc="2026-08-29T07:00:00.000000Z",
        action_type=ActionType.NOTIFY,
        origin=ActionOrigin.DETERMINISTIC_POLICY,
        risk_tier=RiskTier.INVESTIGATE,
        reversibility=Reversibility.NO_CHANGE,
        actor="local_operator",
        target={"kind": "notification", "key": "k4"},
        payload={"msg": "audit test"},
        evidence_ids=("ev-001",),
        evidence_band=ConfidenceBand.HIGH,
        dry_run_completed=False,
    )
    repo.insert_proposal(prop, fingerprint=proposal_fingerprint(prop))

    e1_data = {"kind": "PROPOSAL", "proposal_id": "prop-audit-01"}
    h1 = calculate_entry_hash(GENESIS_HASH, e1_data)
    entry1 = ActionAuditEntry(
        sequence=1,
        recorded_at_utc="2026-08-29T07:00:00.000000Z",
        entry_kind="PROPOSAL",
        proposal_id="prop-audit-01",
        approval_id=None,
        execution_id=None,
        decision="ALLOWED",
        reason="allowed",
        entry_data=e1_data,
        prev_hash=GENESIS_HASH,
        entry_hash=h1,
    )
    repo.append_audit_entry(entry1)

    status, ct, res_bytes = handlers.handle_get("prop-audit-01")
    assert status == 200
    data = json.loads(res_bytes.decode("utf-8"))["data"]
    assert data["proposal"]["proposal_id"] == "prop-audit-01"
    assert len(data["audit_trail"]) == 1
    assert data["audit_chain_verified"] is True
