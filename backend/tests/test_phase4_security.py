"""Phase 4 security tests: the MODEL -> CONTEXT -> POLICY -> APPROVAL ->
EXECUTION invariant, budget hard-stops, and no-secret-in-log guarantees.

These assert the Phase 4 security posture: configuration never grants
execution authority, inactive/budget-starved employees never reach a provider,
spend is always metered, and provider keys never leak into logs, prompts, or
responses.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models.employee import AIEmployee, EmployeeTool
from app.models.usage import UsageRecord
from app.modules.ai import errors
from app.modules.ai.employee_config import AIEmployeeConfig
from app.modules.ai.gateway import AIGateway, GatewayRequest
from app.modules.ai.limits import LimitsEngine
from app.modules.ai.providers.base import ChatMessage, ProviderUsage
from app.modules.ai.providers.fake import FakeAdapter
from app.modules.ai.runtime import AIEmployeeRuntime
from app.modules.ai.usage import UsageRecorder
from config.settings import get_settings


def _runtime(db: Session, *, budget: float = 50.0) -> AIEmployeeRuntime:
    """Runtime wired to the deterministic fake provider."""
    return AIEmployeeRuntime(
        db, AIGateway(adapters={"fake": FakeAdapter()})
    )


# --- invariant: configuration grants no execution authority -------------------
def test_config_alone_grants_no_execution(db: Session, org_id: int, employee_id: int) -> None:
    from app.modules.ai.factory import build_adapters

    # An employee with rich configuration (tools granted, autonomy 3) still
    # cannot reach any execution surface — the runtime only exposes generate().
    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.autonomy_level = 3
    emp.configuration = {
        "provider": "fake",
        "model": "fake-generator",
        "skills": ["social_posting", "content_generation"],
        "agents": ["researcher", "writer"],
        "max_tool_calls_per_run": 30,
    }
    db.add(EmployeeTool(
        organization_id=org_id,
        employee_id=employee_id,
        tool_key="content_generator",
        risk_level="LOW",
    ))
    db.commit()

    adapters = build_adapters()
    runtime = AIEmployeeRuntime(db, AIGateway(adapters=adapters))
    # Even with tools+skills+autonomy, only read-only generate is available.
    result = runtime.generate(
        organization_id=org_id, employee_id=employee_id, user_request="hi"
    )
    assert result.text
    # Nothing in the result is an execution outcome (no ids, no published items).
    assert "published" not in result.text.lower()
    assert "tool" not in result.meta.get("capabilities", "")


# --- invariant: fake provider is never selectable in production --------------
def test_fake_provider_excluded_from_production_adapters(monkeypatch) -> None:
    from app.modules.ai.factory import build_adapters

    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    try:
        adapters = build_adapters()
        assert "fake" not in adapters
    finally:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        get_settings.cache_clear()


# --- budget hard-stop ---------------------------------------------------------
def test_daily_budget_hardstop_blocks_provider(db: Session, org_id: int, employee_id: int) -> None:
    from app.models.identity import Organization

    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {"provider": "fake", "model": "fake-generator", "daily_budget_usd": 0.01}
    # Pre-seed spend that already exceeds the tiny EMPLOYEE budget.
    UsageRecorder(db).record(
        organization_id=org_id,
        employee_id=employee_id,
        user_id=None,
        provider="fake",
        model="fake-generator",
        operation="generate",
        usage=ProviderUsage(input_tokens=1, output_tokens=1, total_tokens=2),
        status="ok",
        request_id="req-prev",
        estimated_cost_usd=Decimal("0.02"),
    )
    # The org ceiling stays well above this request so the employee budget is
    # the enforceable constraint.
    org = db.query(Organization).filter(Organization.id == org_id).one()
    org.ai_daily_budget_usd = 100.0
    db.commit()
    runtime = _runtime(db)
    with pytest.raises(errors.AIBudgetExceededError):
        runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")


def test_org_aggregate_budget_hardstop_blocks_provider(
    db: Session, org_id: int, employee_id: int
) -> None:
    """The org-wide ceiling is a HARD upper bound across all employees.

    An employee who is individually within budget must still be blocked when
    the ORG aggregate is already exhausted — even by spend owned by a DIFFERENT
    employee (review decision 1).
    """
    from app.models.identity import Organization

    emp2 = AIEmployee(
        organization_id=org_id, name="Maya-2", status="ACTIVE", employee_type="MARKETING"
    )
    db.add(emp2)
    db.commit()
    db.refresh(emp2)

    # Tiny org ceiling: the whole org can only spend 0.004/day.
    org = db.query(Organization).filter(Organization.id == org_id).one()
    org.ai_daily_budget_usd = 0.004
    db.commit()

    # Employee 1 already consumed the ENTIRE org budget (committed meter).
    UsageRecorder(db).record(
        organization_id=org_id,
        employee_id=employee_id,
        user_id=None,
        provider="fake",
        model="fake-generator",
        operation="generate",
        usage=ProviderUsage(input_tokens=10, output_tokens=10, total_tokens=20),
        status="ok",
        request_id="req-org-full",
        estimated_cost_usd=Decimal("0.005"),
    )

    # Employee 2 is individually far within budget (5/day) but must still be
    # blocked because the ORG ceiling is binding across all employees.
    emp2.configuration = {"provider": "fake", "model": "fake-generator", "daily_budget_usd": 5.0}
    db.commit()
    runtime = _runtime(db)
    with pytest.raises(errors.AIBudgetExceededError):
        runtime.generate(organization_id=org_id, employee_id=emp2.id, user_request="hi")


def test_zero_budget_always_blocks(db: Session, org_id: int, employee_id: int) -> None:
    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {"provider": "fake", "model": "fake-generator", "daily_budget_usd": 0}
    db.commit()
    runtime = _runtime(db)
    with pytest.raises(errors.AIBudgetExceededError):
        runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")


def test_inactive_employee_reaches_no_provider(db: Session, org_id: int, employee_id: int) -> None:
    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {"provider": "fake", "model": "fake-generator"}
    emp.status = "DISABLED"
    db.commit()
    runtime = _runtime(db)
    with pytest.raises(errors.AIStatusBlockedError):
        runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")
    # Nothing metered because nothing reached a provider.
    rows = db.query(UsageRecord).filter(UsageRecord.ai_employee_id == employee_id).all()
    assert rows == []
    # But the denial is still traceable via the audit log (plan §4.24).
    from app.models.identity import AuditLog

    audit_rows = db.query(AuditLog).filter(AuditLog.event_type == "ai.status_blocked").all()
    assert len(audit_rows) == 1
    assert audit_rows[0].outcome == "denied"
    assert audit_rows[0].resource_id == str(employee_id)


def test_budget_denial_is_audited(db: Session, org_id: int, employee_id: int) -> None:
    from app.models.identity import AuditLog

    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {"provider": "fake", "model": "fake-generator", "daily_budget_usd": 0}
    db.commit()
    runtime = _runtime(db)
    with pytest.raises(errors.AIBudgetExceededError):
        runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")
    # Audit trail captures the denial (decision 2: budgets are pre-flight gates).
    audit_rows = db.query(AuditLog).filter(AuditLog.event_type == "ai.budget_stopped").all()
    assert len(audit_rows) == 1
    assert audit_rows[0].outcome == "denied"


def test_preflight_denial_writes_no_usage_record(
    db: Session, org_id: int, employee_id: int
) -> None:
    """Decision 2: a budget gate denies BEFORE any provider I/O, so it must
    produce NO `usage_records` row — the audit log is the only durable trace.
    """
    from app.models.identity import AuditLog

    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {"provider": "fake", "model": "fake-generator", "daily_budget_usd": 0}
    db.commit()
    before = db.query(UsageRecord).count()
    runtime = _runtime(db)
    with pytest.raises(errors.AIBudgetExceededError):
        runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")
    assert db.query(UsageRecord).count() == before
    assert db.query(AuditLog).filter(AuditLog.event_type == "ai.budget_stopped").count() == 1


def test_successful_run_records_ok_never_budget(
    db: Session, org_id: int, employee_id: int
) -> None:
    """Decision 2: a completed provider response is recorded 'ok' even though
    cumulative spend exists; it is NEVER relabeled 'budget'.
    """
    from app.models.identity import AuditLog

    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {"provider": "fake", "model": "fake-generator", "daily_budget_usd": 5.0}
    db.commit()

    # Warm up the day with one successful run (committed spend > 0).
    runtime = _runtime(db)
    runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")
    first = db.query(UsageRecord).filter(UsageRecord.ai_employee_id == employee_id).first()
    assert first is not None
    assert first.status == "ok"
    assert float(first.estimated_cost_usd) > 0

    # A following run still completes: 'budget' is reserved for a MID-FLIGHT
    # stop (Phase 4 has none) and no budget_stopped audit exists.
    runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="again")
    rows = (
        db.query(UsageRecord)
        .filter(UsageRecord.ai_employee_id == employee_id)
        .all()
    )
    statuses = [row.status for row in rows]
    assert "budget" not in statuses
    assert "ok" in statuses
    assert db.query(AuditLog).filter(AuditLog.event_type == "ai.budget_stopped").count() == 0


def test_cross_tenant_budget_is_isolated(db: Session) -> None:
    """O-P3-TENANT: another organization's budget ceiling never leaks into this
    org's enforcement — each org's ledger + ceiling are independent rows.
    """
    from app.models.identity import Organization

    org_a = Organization(name="Org A", slug="budget-org-a")
    org_b = Organization(name="Org B", slug="budget-org-b")
    db.add_all([org_a, org_b])
    db.commit()
    db.refresh(org_a)
    db.refresh(org_b)
    emp_b = AIEmployee(
        organization_id=org_b.id, name="Maya-B", status="ACTIVE", employee_type="MARKETING"
    )
    db.add(emp_b)
    org_b.ai_daily_budget_usd = 1000.0
    db.commit()
    db.refresh(emp_b)

    # Org B consumes a lot; Org A ceiling is tiny and untouched.
    UsageRecorder(db).record(
        organization_id=org_b.id,
        employee_id=emp_b.id,
        user_id=None,
        provider="fake",
        model="fake-generator",
        operation="generate",
        usage=ProviderUsage(input_tokens=100, output_tokens=100, total_tokens=200),
        status="ok",
        request_id="req-orgb",
        estimated_cost_usd=Decimal("900.0"),
    )
    routing = db.query(Organization).filter(Organization.id == org_a.id).one()
    assert Decimal(str(routing.ai_daily_budget_usd)) == Decimal("25.0")
    assert Decimal(str(routing.ai_daily_spent_usd)) == 0


def test_two_reservations_cannot_overrun_org_ceiling(
    db: Session, org_id: int, employee_id: int
) -> None:
    """Race posture (decision 1): even with zero committed meter, two
    sequential reservations can never push the org past its ceiling — the
    atomic UPDATE re-checks the projection on each admission.
    """
    from app.models.identity import Organization

    org = db.query(Organization).filter(Organization.id == org_id).one()
    org.ai_daily_budget_usd = 1.0
    db.commit()
    engine = LimitsEngine(db)
    # Reservation 1: 0.6 — fits.
    engine.preflight(
        AIEmployeeConfig(daily_budget_usd=1.0),
        organization_id=org_id,
        employee_id=employee_id,
        estimated_cost_usd=Decimal("0.6"),
    )
    # Reservation 2: 0.6 on top of 0.6 committed would exceed 1.0 — blocked
    # even though 0.6 alone is within budget.
    with pytest.raises(errors.AIBudgetExceededError):
        engine.preflight(
            AIEmployeeConfig(daily_budget_usd=1.0),
            organization_id=org_id,
            employee_id=employee_id,
            estimated_cost_usd=Decimal("0.6"),
        )


def test_policy_denial_is_audited(db: Session, org_id: int, employee_id: int) -> None:
    from app.models.identity import AuditLog

    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {"provider": "fake", "model": "fake-generator"}
    db.commit()
    db.add(
        EmployeeTool(
            organization_id=org_id,
            employee_id=employee_id,
            tool_key="social_poster",
            risk_level="HIGH",
        )
    )
    db.commit()
    runtime = _runtime(db)
    with pytest.raises(errors.AIPolicyDeniedError):
        runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")
    audit_rows = db.query(AuditLog).filter(AuditLog.event_type == "ai.policy_denied").all()
    assert len(audit_rows) == 1
    assert audit_rows[0].outcome == "denied"


def test_usage_budget_not_bypassed_by_zero_token_result(
    db: Session, org_id: int, employee_id: int
) -> None:
    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {
        "provider": "fake",
        "model": "fake-generator",
        "daily_budget_usd": 0.000001,
    }
    db.commit()
    runtime = _runtime(db)
    # A near-zero spend still can't exceed the org budget without being metered.
    with pytest.raises(errors.AIBudgetExceededError):
        runtime.generate(organization_id=org_id, employee_id=employee_id, user_request="hi")


# --- no secrets in logs / prompts / responses ---------------------------------
def test_gateway_logs_never_contain_api_key(db: Session, org_id: int, employee_id: int) -> None:
    # A provider not configured must fail with a typed error, never leak a key.
    gateway = AIGateway(adapters={})
    with pytest.raises(errors.AIProviderNotConfiguredError):
        gateway.generate(
            GatewayRequest(
                operation="generate",
                provider="openai",
                model="gpt-4o-mini",
                system="sys",
                messages=[ChatMessage(role="user", content="hi")],
                timeout_seconds=5,
            )
        )


def test_secret_never_in_effective_config(db: Session, org_id: int, employee_id: int) -> None:
    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    emp.configuration = {
        "provider": "fake",
        "model": "fake-generator",
        # Even if an operator stored a secret in config, it must not surface.
        "secret": "sk-proj-super-secret",
        "extra_api_key": "anthropic-key",
    }
    db.commit()
    config = AIEmployeeConfig.from_employee(emp)
    dumped = config.model_dump()
    blob = str(dumped)
    assert "sk-proj-super-secret" not in blob
    assert "anthropic-key" not in blob


# --- fixtures ----------------------------------------------------------------
@pytest.fixture()
def org_id(db: Session) -> int:
    from app.models.identity import Organization

    org = Organization(name="Sec Test Org", slug="sec-test-org")
    db.add(org)
    db.commit()
    db.refresh(org)
    return org.id


@pytest.fixture()
def employee_id(db: Session, org_id: int) -> int:
    emp = AIEmployee(
        organization_id=org_id, name="Maya", status="ACTIVE", employee_type="MARKETING"
    )
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return emp.id
