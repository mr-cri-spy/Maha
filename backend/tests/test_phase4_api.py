"""Phase 4 API tests: authenticated access, RBAC, tenant isolation, config
lifecycle, effective policy, budget/usage reads, and mass-assignment guardrails.

These run the real FastAPI app against an in-memory DB — no network. RBAC:
reads are VIEWER+, config writes are MANAGER+. Cross-tenant access returns 404.
The public API exposes no real provider calls (dev-only echo validates wiring).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.usage import UsageRecord
from tests.phase3_helpers import (
    add_member,
    create_employee,
    create_org,
    employee_row,
    provision_user,
)


# --- helpers -----------------------------------------------------------------
def _seed(client: TestClient, auth: Callable[..., dict[str, str]], db: Session) -> dict[str, Any]:
    provision_user(db, "phase4owner", "owner@example.com")
    org = create_org(client, auth, sub="phase4owner", slug="phase4-org", name="Phase4 Org")
    # create_org already makes each creator the org OWNER.
    for sub, role in (("phase4mgr", "MANAGER"), ("phase4view", "VIEWER")):
        user = provision_user(db, sub, f"{sub}@example.com")
        add_member(db, organization_id=org["id"], user=user, role=role)
    provision_user(db, "phase4other", "other@example.com")
    other_org = create_org(client, auth, sub="phase4other", slug="phase4-other", name="Other Org")
    emp = create_employee(client, auth, organization_id=org["id"], sub="phase4owner")
    return {"org": org, "emp": emp, "other_org": other_org}


def _config_url(org_id: int, emp_id: int) -> str:
    return f"/api/v1/organizations/{org_id}/employees/{emp_id}/configuration"


def _policy_url(org_id: int, emp_id: int) -> str:
    return f"/api/v1/organizations/{org_id}/employees/{emp_id}/effective-policy"


# --- authenticated access ----------------------------------------------------
def test_ai_models_requires_auth(client: TestClient) -> None:
    resp = client.get("/api/v1/organizations/1/ai/models")
    assert resp.status_code == 401


def test_ai_models_available_to_member(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.get(
        f"/api/v1/organizations/{data['org']['id']}/ai/models",
        headers=auth_header("phase4view"),
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert isinstance(payload, list)
    keys = {item["key"] for item in payload}
    assert "gpt-4o-mini" in keys and "gpt-4o" in keys
    # Public catalog must not leak provider secrets/config.
    assert all("api_key" not in item for item in payload)


# --- tenant isolation --------------------------------------------------------
def test_cross_tenant_ai_reads_404(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.get(
        f"/api/v1/organizations/{data['other_org']['id']}/ai/models",
        headers=auth_header("phase4mgr"),
    )
    assert resp.status_code == 404


def test_cross_tenant_usage_read_404(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.get(
        f"/api/v1/organizations/{data['other_org']['id']}/ai/usage",
        headers=auth_header("phase4mgr"),
    )
    assert resp.status_code == 404


def test_cross_tenant_config_patch_404(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.patch(
        _config_url(data["other_org"]["id"], data["emp"]["id"]),
        json={"model": "gpt-4o"},
        headers=auth_header("phase4mgr"),
    )
    assert resp.status_code == 404


# --- RBAC --------------------------------------------------------------------
def test_usage_read_requires_manager(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    db.add(
        UsageRecord(
            organization_id=data["org"]["id"],
            provider="fake",
            model="fake-generator",
            operation="generate",
            request_id="req-x",
            status="ok",
        )
    )
    db.commit()
    # VIEWER is denied; MANAGER can read.
    resp = client.get(
        f"/api/v1/organizations/{data['org']['id']}/ai/usage",
        headers=auth_header("phase4view"),
    )
    assert resp.status_code == 403
    resp = client.get(
        f"/api/v1/organizations/{data['org']['id']}/ai/usage",
        headers=auth_header("phase4mgr"),
    )
    assert resp.status_code == 200
    rows = resp.json()
    assert rows and rows[0]["request_id"] == "req-x"


def test_config_patch_requires_manager(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    # VIEWER cannot write config.
    resp = client.patch(
        _config_url(data["org"]["id"], data["emp"]["id"]),
        json={"model": "gpt-4o"},
        headers=auth_header("phase4view"),
    )
    assert resp.status_code == 403
    # MANAGER can.
    resp = client.patch(
        _config_url(data["org"]["id"], data["emp"]["id"]),
        json={"model": "gpt-4o"},
        headers=auth_header("phase4mgr"),
    )
    assert resp.status_code == 200
    assert resp.json()["model"] == "gpt-4o"


def test_echo_requires_manager(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    url = f"/api/v1/organizations/{data['org']['id']}/ai/echo?employee_id={data['emp']['id']}"
    resp = client.post(url, json={"prompt": "hi"}, headers=auth_header("phase4view"))
    assert resp.status_code == 403


# --- config lifecycle --------------------------------------------------------
def test_config_patch_unknown_model_rejected(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.patch(
        _config_url(data["org"]["id"], data["emp"]["id"]),
        json={"model": "does-not-exist"},
        headers=auth_header("phase4mgr"),
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert isinstance(detail, dict) and detail.get("code") == "AI_UNKNOWN_MODEL"


def test_config_patch_invalid_limits_rejected(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.patch(
        _config_url(data["org"]["id"], data["emp"]["id"]),
        json={"max_retries": 99},
        headers=auth_header("phase4mgr"),
    )
    # Out-of-range limit values are rejected at the schema boundary (422) or
    # the internal validation boundary (400) — never accepted silently.
    assert resp.status_code in (400, 422)


def test_config_patch_mass_assignment_safe(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.patch(
        _config_url(data["org"]["id"], data["emp"]["id"]),
        json={"status": "DISABLED", "is_primary": True, "temperature": 0.2},
        headers=auth_header("phase4mgr"),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "temperature" in body and body["temperature"] == 0.2
    assert "status" not in body


def test_echo_returns_validated_config(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    emp = employee_row(db, organization_id=data["org"]["id"])
    emp.configuration = {"provider": "fake", "model": "fake-generator", "max_retries": 1}
    db.commit()
    url = f"/api/v1/organizations/{data['org']['id']}/ai/echo?employee_id={data['emp']['id']}"
    resp = client.post(url, json={"prompt": "hello"}, headers=auth_header("phase4mgr"))
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "fake"
    assert body["model"] == "fake-generator"
    assert body["max_retries"] == 1
    assert body["operation"] == "echo"


def test_echo_returns_404_in_production(
    client: TestClient, auth_header, db: Session, monkeypatch
) -> None:
    from config.settings import get_settings

    data = _seed(client, auth_header, db)
    url = f"/api/v1/organizations/{data['org']['id']}/ai/echo?employee_id={data['emp']['id']}"
    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    try:
        resp = client.post(url, json={"prompt": "hello"}, headers=auth_header("phase4mgr"))
        assert resp.status_code == 404
    finally:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        get_settings.cache_clear()


def test_echo_does_not_meter_usage(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    url = f"/api/v1/organizations/{data['org']['id']}/ai/echo?employee_id={data['emp']['id']}"
    resp = client.post(url, json={"prompt": "hello"}, headers=auth_header("phase4mgr"))
    assert resp.status_code == 200
    # Echo never reaches a provider so nothing is metered.
    rows = db.query(UsageRecord).filter(
        UsageRecord.organization_id == data["org"]["id"]
    ).all()
    assert rows == []


# --- effective policy --------------------------------------------------------
def test_effective_policy_readable_by_viewer(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    resp = client.get(
        _policy_url(data["org"]["id"], data["emp"]["id"]),
        headers=auth_header("phase4view"),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["employee_id"] == data["emp"]["id"]
    assert body["decision_allowed"] in (True, False)


def test_effective_policy_reflects_high_risk_tool(
    client: TestClient, auth_header, db: Session
) -> None:
    from app.models.employee import EmployeeTool

    data = _seed(client, auth_header, db)
    db.add(
        EmployeeTool(
            organization_id=data["org"]["id"],
            employee_id=data["emp"]["id"],
            tool_key="social_poster",
            risk_level="HIGH",
            created_by_user_id=None,
        )
    )
    db.commit()
    resp = client.get(
        _policy_url(data["org"]["id"], data["emp"]["id"]),
        headers=auth_header("phase4view"),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["high_risk_tools"] == ["social_poster"]
    assert body["decision_allowed"] is False


# --- budget ------------------------------------------------------------------
def test_budget_readout_backend_truth(client: TestClient, auth_header, db: Session) -> None:
    data = _seed(client, auth_header, db)
    emp = employee_row(db, organization_id=data["org"]["id"])
    emp.configuration = {"provider": "fake", "model": "fake-generator", "daily_budget_usd": 5.0}
    db.commit()
    resp = client.get(
        f"/api/v1/organizations/{data['org']['id']}/ai/budget",
        headers=auth_header("phase4view"),
    )
    assert resp.status_code == 200
    body = resp.json()
    # Organization-wide budget is the hard ceiling (review decision 1).
    assert body["organization_daily_budget_usd"] >= 25.0
    assert body["organization_spent_today_usd"] >= 0
    assert body["daily_budget_usd"] == body["organization_daily_budget_usd"]
    assert body["spent_today_usd"] >= 0
    assert body["remaining_today_usd"] >= 0
    assert body["employee_id"] is None

    # With employee_id the per-employee ceiling is reported.
    resp = client.get(
        f"/api/v1/organizations/{data['org']['id']}/ai/budget?employee_id={emp.id}",
        headers=auth_header("phase4view"),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["employee_id"] == emp.id
    assert body["daily_budget_usd"] == 5.0
    assert body["spent_today_usd"] >= 0
    assert body["remaining_today_usd"] >= 0
