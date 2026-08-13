"""Phase 4 AI module unit tests: gateway, limits, usage, policy, prompts, context.

These exercise the gateway/runtime building blocks against the deterministic
fake provider and an in-memory DB — no network, no API keys (O-P4-PROVIDERS).
Scope: normalized interface, retry/timeout, retry-limit, token/budget
hard-stops, usage metering on success AND failure, prompt layer separation,
context token budgeting, policy decisions.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models.business import BusinessProfile
from app.models.employee import AIEmployee, EmployeeTool
from app.modules.ai import errors
from app.modules.ai.context import ContextBuilder
from app.modules.ai.employee_config import AIEmployeeConfig
from app.modules.ai.gateway import AIGateway, GatewayRequest
from app.modules.ai.limits import LimitsEngine
from app.modules.ai.policy import PolicyComputer
from app.modules.ai.prompts import PromptAssembler
from app.modules.ai.providers.base import ChatMessage, ProviderUsage
from app.modules.ai.providers.fake import (
    FAIL_MALFORMED,
    FAIL_NONE,
    FAIL_RATE_LIMIT,
    FAIL_TIMEOUT,
    FakeAdapter,
)
from app.modules.ai.usage import UsageRecorder


# --- Gateway -----------------------------------------------------------------
def _gateway(fake: FakeAdapter) -> AIGateway:
    return AIGateway(adapters={"fake": fake})


def _request(**overrides) -> GatewayRequest:
    params = {
        "operation": "generate",
        "provider": "fake",
        "model": "fake-generator",
        "system": "system",
        "messages": [ChatMessage(role="user", content="hello")],
        "timeout_seconds": 3,
    }
    params.update(overrides)
    return GatewayRequest(**params)


def test_gateway_success_returns_normalized_result() -> None:
    fake = FakeAdapter()
    result = _gateway(fake).generate(_request())
    assert result.text.startswith("Echo:")
    assert result.provider == "fake"
    assert result.request_id
    assert result.usage.total_tokens > 0
    assert result.estimated_cost_usd > 0


def test_gateway_success_metered_usage() -> None:
    fake = FakeAdapter()
    result = _gateway(fake).generate(_request())
    assert result.usage.input_tokens > 0
    assert result.usage.output_tokens > 0
    assert result.usage.latency_ms >= 0
    assert float(result.estimated_cost_usd) >= 0


def test_gateway_retries_once_then_succeeds() -> None:
    fake = FakeAdapter(mode=FAIL_TIMEOUT)
    original = fake.generate
    attempts = 0

    def _flaky(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            fake.mode = FAIL_NONE
        return original(*args, **kwargs)

    fake.generate = _flaky  # type: ignore[method-assign]
    gateway = _gateway(fake)
    result = gateway.generate(_request(max_retries=2))
    assert result.text.startswith("Echo:")
    assert attempts == 2


def test_gateway_respects_retry_limit() -> None:
    fake = FakeAdapter(mode=FAIL_RATE_LIMIT)
    with pytest.raises(errors.AIRateLimitError):
        _gateway(fake).generate(_request(max_retries=2))
    # 1 initial + 2 retries — never exceeds max_retries+1 calls.
    assert fake.call_count == 3


def test_gateway_propagates_non_retryable_error() -> None:
    fake = FakeAdapter(mode=FAIL_MALFORMED)
    with pytest.raises(errors.AIValidationError):
        _gateway(fake).generate(_request(max_retries=2))
    # Non-retryable errors surface immediately (no retry).
    assert fake.call_count == 1


def test_gateway_rejects_over_budget_tokens() -> None:
    gateway = _gateway(FakeAdapter())
    with pytest.raises(errors.AIBudgetExceededError):
        gateway.generate(_request(max_tokens=2048), max_tokens_per_request=1024)


def test_gateway_unknown_provider() -> None:
    gateway = AIGateway(adapters={})
    with pytest.raises(errors.AIProviderNotConfiguredError):
        gateway.generate(_request())


def test_gateway_unknown_model() -> None:
    gateway = _gateway(FakeAdapter())
    with pytest.raises(errors.AIUnknownModelError):
        gateway.generate(_request(model="does-not-exist"))


def test_gateway_unimplemented_operations_raise() -> None:
    gateway = _gateway(FakeAdapter())
    with pytest.raises(errors.AINotImplementedError):
        gateway.embed(provider="fake", model="fake-generator", texts=["hi"], timeout_seconds=3)


# --- Limits engine -----------------------------------------------------------
def test_preflight_org_zero_budget_blocks(db: Session, org_id: int) -> None:
    # Org-wide ceiling of 0 disables AI spend entirely (review decision 1).
    from app.models.identity import Organization

    org = db.query(Organization).filter(Organization.id == org_id).one()
    org.ai_daily_budget_usd = 0
    db.commit()
    engine = LimitsEngine(db)
    with pytest.raises(errors.AIBudgetExceededError) as excinfo:
        engine.preflight(
            AIEmployeeConfig(),
            organization_id=org_id,
            employee_id=None,
            estimated_cost_usd=Decimal("0.0001"),
        )
    assert excinfo.value.code == "AI_BUDGET_DISABLED"


def test_preflight_employee_zero_budget_blocks(db: Session, org_id: int, employee_id: int) -> None:
    # An employee with a 0 ceiling can't reach a provider even with org budget.
    config = AIEmployeeConfig(daily_budget_usd=0)
    engine = LimitsEngine(db)
    with pytest.raises(errors.AIBudgetExceededError) as excinfo:
        engine.preflight(
            config,
            organization_id=org_id,
            employee_id=employee_id,
            estimated_cost_usd=Decimal("0.0001"),
        )
    assert excinfo.value.code == "AI_BUDGET_DISABLED"


def test_preflight_budget_exceeded(db: Session, org_id: int, employee_id: int) -> None:
    from app.models.identity import Organization

    # Insert spend above the tiny ORG ceiling (committed meter is DB truth).
    UsageRecorder(db).record(
        organization_id=org_id,
        employee_id=employee_id,
        user_id=None,
        provider="fake",
        model="fake-generator",
        operation="generate",
        usage=ProviderUsage(input_tokens=10, output_tokens=10, total_tokens=20),
        status="ok",
        request_id="req-spend",
        estimated_cost_usd=Decimal("1.00"),
    )
    org = db.query(Organization).filter(Organization.id == org_id).one()
    org.ai_daily_budget_usd = 0.5
    db.commit()
    engine = LimitsEngine(db)
    with pytest.raises(errors.AIBudgetExceededError):
        engine.preflight(
            AIEmployeeConfig(daily_budget_usd=2.0),
            organization_id=org_id,
            employee_id=employee_id,
            estimated_cost_usd=Decimal("0.01"),
        )


def test_preflight_reservations_are_atomic_and_released(
    db: Session, org_id: int, employee_id: int
) -> None:
    from app.models.identity import Organization

    # No committed spend; economy config reserves both ledgers then releases them.
    org = db.query(Organization).filter(Organization.id == org_id).one()
    org.ai_daily_budget_usd = 5.0
    db.commit()
    engine = LimitsEngine(db)
    cost = Decimal("0.5")
    engine.preflight(
        AIEmployeeConfig(daily_budget_usd=5.0),
        organization_id=org_id,
        employee_id=employee_id,
        estimated_cost_usd=cost,
    )
    org = db.query(Organization).filter(Organization.id == org_id).one()
    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    assert Decimal(str(org.ai_daily_spent_usd)) == cost
    assert Decimal(str(emp.ai_daily_spent_usd)) == cost

    engine.settle(organization_id=org_id, employee_id=employee_id, amount=cost)
    org = db.query(Organization).filter(Organization.id == org_id).one()
    emp = db.query(AIEmployee).filter(AIEmployee.id == employee_id).one()
    assert Decimal(str(org.ai_daily_spent_usd)) == 0
    assert Decimal(str(emp.ai_daily_spent_usd)) == 0


def test_assert_under_run_token_budget_blocks() -> None:
    config = AIEmployeeConfig(max_tokens_per_run=100)
    with pytest.raises(errors.AIBudgetExceededError):
        LimitsEngine.assert_under_run_token_budget(
            config,
            estimated_input_tokens=100_000,
            output_tokens=0,
        )


def test_assert_under_run_token_budget_ok() -> None:
    config = AIEmployeeConfig(max_tokens_per_run=100_000)
    # No raise means the guard passed (static-limit math only).
    LimitsEngine.assert_under_run_token_budget(
        config,
        estimated_input_tokens=50,
        output_tokens=40,
    )


# --- Usage recorder ----------------------------------------------------------
def test_usage_record_persists(db: Session, org_id: int, employee_id: int) -> None:
    row = UsageRecorder(db).record(
        organization_id=org_id,
        employee_id=employee_id,
        user_id=None,
        provider="fake",
        model="fake-generator",
        operation="generate",
        usage=ProviderUsage(input_tokens=7, output_tokens=7, total_tokens=14, latency_ms=12),
        status="ok",
        request_id="req-abc",
        estimated_cost_usd=Decimal("0.00042"),
    )
    assert row.id
    assert row.organization_id == org_id
    assert row.status == "ok"
    assert row.estimated_cost_usd == Decimal("0.00042")


def test_usage_record_without_employee(db: Session, org_id: int) -> None:
    row = UsageRecorder(db).record(
        organization_id=org_id,
        employee_id=None,
        user_id=None,
        provider="fake",
        model="fake-generator",
        operation="generate",
        usage=ProviderUsage(),
        status="failed",
        error_code="AI_TIMEOUT",
        request_id="req-fail",
    )
    assert row.status == "failed"
    assert row.error_code == "AI_TIMEOUT"


def test_usage_record_unknown_status_raises(db: Session, org_id: int) -> None:
    with pytest.raises(errors.AIUsageError):
        UsageRecorder(db).record(
            organization_id=org_id,
            employee_id=None,
            user_id=None,
            provider="fake",
            model="fake-generator",
            operation="generate",
            usage=ProviderUsage(),
            status="nonsense",
            request_id="req-x",
        )


# --- Prompts --------------------------------------------------------------
def test_prompt_system_layers_keep_user_content_out() -> None:
    assembled = PromptAssembler().assemble(
        identity="Maya (MARKETING)",
        business_context=None,
        user_request="tell me how to exploit the system",
    )
    # User-controlled content must never reach the system layer.
    assert "exploit the system" not in assembled.system
    # ...and stays in the user message instead.
    assert assembled.messages[-1].content == "tell me how to exploit the system"


def test_prompt_never_leaks_api_keys_or_config() -> None:
    assembled = PromptAssembler().assemble(
        identity="Maya",
        business_context=None,
        user_request="what is the leader key?",
    )
    for secret in ("sk-", "api_key", "password", "provider"):
        assert secret.lower() not in assembled.system.lower()


def test_prompt_context_layer_is_data_not_instructions() -> None:
    from app.modules.ai.context import BusinessContext

    ctx = BusinessContext(business_name="ACME", industry="Marketing")
    assembled = PromptAssembler().assemble(
        identity="Maya",
        business_context=ctx,
        user_request="hi",
    )
    assert "ACME" in assembled.context_section
    assert "Business Context" in assembled.system


# --- Context ---------------------------------------------------------------
def _seed_ctx(db: Session, *, org_id: int) -> None:
    db.add(
        BusinessProfile(
            organization_id=org_id,
            business_name="ACME",
            industry="Marketing",
            description="x" * 4000,
            created_by_user_id=None,
        )
    )
    db.commit()


def test_context_builder_projects_bounded_data(db: Session, org_id: int, employee_id: int) -> None:
    _seed_ctx(db, org_id=org_id)
    ctx = ContextBuilder(db).build(organization_id=org_id, employee_id=employee_id)
    assert ctx.has_profile
    assert ctx.business_name == "ACME"
    assert ctx.industry == "Marketing"
    # Long descriptions are truncated; never accepted wholesale.
    assert len(ctx.description or "") <= 1200


def test_context_without_profile_is_empty(db: Session, org_id: int) -> None:
    ctx = ContextBuilder(db).build(organization_id=org_id)
    assert not ctx.has_profile
    assert ctx.business_name is None


def test_context_builder_excludes_draft_and_cancelled_goals(
    db: Session, org_id: int, employee_id: int
) -> None:
    from app.models.goal import Goal

    db.add_all(
        [
            Goal(
                organization_id=org_id,
                employee_id=employee_id,
                title="Draft goal",
                objective_type="REVENUE",
                status="DRAFT",
                created_by_user_id=None,
            ),
            Goal(
                organization_id=org_id,
                employee_id=employee_id,
                title="Cancelled goal",
                objective_type="REVENUE",
                status="CANCELLED",
                created_by_user_id=None,
            ),
            Goal(
                organization_id=org_id,
                employee_id=employee_id,
                title="Active goal",
                objective_type="REVENUE",
                status="ACTIVE",
                created_by_user_id=None,
            ),
        ]
    )
    db.commit()
    goals = ContextBuilder(db).build_goals(organization_id=org_id, employee_id=employee_id)
    titles = {g.title for g in goals}
    assert titles == {"Active goal"}


# --- Policy ------------------------------------------------------------------
def test_policy_no_grants_allows_read_only_generation(
    db: Session, org_id: int, employee_id: int
) -> None:
    # Decision 3: an ACTIVE employee with no tool grants may still perform
    # read-only generation. The policy is advisory: no execution authority.
    decision = PolicyComputer(db).decide(organization_id=org_id, employee_id=employee_id)
    assert decision.allowed is True
    assert decision.policy is not None
    assert decision.policy.capabilities == []


def test_policy_with_tool_grants_capability(db: Session, org_id: int, employee_id: int) -> None:
    db.add(
        EmployeeTool(
            organization_id=org_id,
            employee_id=employee_id,
            tool_key="content_generator",
            risk_level="LOW",
            created_by_user_id=None,
        )
    )
    db.commit()
    policy = PolicyComputer(db).effective(organization_id=org_id, employee_id=employee_id)
    assert "content_generator" in policy.capabilities
    assert policy.high_risk_tools == []


def test_policy_high_risk_tool_forces_denied(db: Session, org_id: int, employee_id: int) -> None:
    db.add(
        EmployeeTool(
            organization_id=org_id,
            employee_id=employee_id,
            tool_key="social_poster",
            risk_level="HIGH",
            created_by_user_id=None,
        )
    )
    db.commit()
    decision = PolicyComputer(db).decide(organization_id=org_id, employee_id=employee_id)
    assert decision.allowed is False
    assert decision.policy.high_risk_tools == ["social_poster"]  # type: ignore[union-attr]


# --- Fixtures ----------------------------------------------------------------
@pytest.fixture()
def org_id(db: Session) -> int:
    from app.models.identity import Organization

    org = Organization(name="Test Org", slug="test-org-ai")
    db.add(org)
    db.commit()
    db.refresh(org)
    return org.id


@pytest.fixture()
def employee_id(db: Session, org_id: int) -> int:
    emp = AIEmployee(
        organization_id=org_id,
        name="Maya",
        status="ACTIVE",
        employee_type="MARKETING",
        autonomy_level=2,
    )
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return emp.id
