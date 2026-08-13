"""AI module service layer: configuration, catalog, budget, and runtime-binding
for the API layer. All tenant scoping flows through the resolved org context;
no cross-tenant escape exists here (O-P3-TENANT).
"""

from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.usage import UsageRecord
from app.modules.ai import errors
from app.modules.ai.config_service import AIConfigService
from app.modules.ai.employee_config import AIEmployeeConfig
from app.modules.ai.policy import PolicyComputer
from app.modules.ai.registry import MODEL_REGISTRY

_USAGE_STATUSES = ("ok", "failed", "blocked", "denied", "budget")


def effective_config(
    db: Session, *, organization_id: int, employee_id: int
) -> AIEmployeeConfig:
    """Return the effective, validated AI configuration for an employee."""
    return AIConfigService(db).effective_config(
        organization_id=organization_id, employee_id=employee_id
    )


def patch_config(
    db: Session,
    *,
    organization_id: int,
    employee_id: int,
    values: dict,
) -> AIEmployeeConfig:
    """Persist validated configuration fields onto the employee row.

    `values` is already restricted to allowed keys by the Pydantic schema
    (mass-assignment safe). Provider/model validity is checked on write so a
    bad pair cannot be stored (AI-06). Returns the new effective config.
    """
    from app.models.employee import AIEmployee

    employee = (
        db.query(AIEmployee)
        .filter(
            AIEmployee.organization_id == organization_id,
            AIEmployee.id == employee_id,
        )
        .one_or_none()
    )
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found"
        )

    current = AIEmployeeConfig.from_employee(employee)
    merged = current.model_dump()
    merged.update(values)

    # Validate provider/model on write; raise 400 with the typed error payload.
    try:
        candidate = AIEmployeeConfig.model_validate(merged)
        candidate.validate_provider_model()
    except errors.AIValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.as_dict(),
        ) from exc

    # Persist only the flattened allowed keys (ignore nested skill/agents override).
    permitted = {
        "model",
        "provider",
        "temperature",
        "max_tokens_per_request",
        "max_tokens_per_run",
        "max_tool_calls_per_run",
        "max_retries",
        "timeout_seconds",
        "daily_budget_usd",
        "skills",
        "agents",
    }
    delta = {k: v for k, v in merged.items() if k in permitted and v != current.model_dump().get(k)}
    config_row = employee.configuration or {}
    config_row.update(delta)
    employee.configuration = config_row
    db.commit()
    return AIEmployeeConfig.from_employee(employee)


def list_models() -> list[dict]:
    """Public model catalog (safe; no pricing internals/logic leakage)."""
    return [
        {
            "key": spec.key,
            "provider": spec.provider,
            "context_window": spec.context_window,
            "input_cost_per_1k": str(spec.input_cost_per_1k),
            "output_cost_per_1k": str(spec.output_cost_per_1k),
            "supports": sorted(spec.capabilities),
        }
        for spec in sorted(MODEL_REGISTRY.values(), key=lambda s: s.key)
    ]


def effective_policy(
    db: Session, *, organization_id: int, employee_id: int
) -> dict:
    """Return the effective policy snapshot + phase-4 decision (read-only)."""
    computer = PolicyComputer(db)
    policy = computer.effective(organization_id=organization_id, employee_id=employee_id)
    decision = computer.decide(organization_id=organization_id, employee_id=employee_id)
    return {
        **policy.as_dict(),
        "decision_allowed": decision.allowed,
        "decision_reason": decision.reason,
    }


def echo(
    db: Session,
    *,
    organization_id: int,
    employee_id: int,
    prompt: str,
) -> dict:
    """Dev-only echo: returns the validated gateway config + prompt assembly
    for a model registry check WITHOUT calling any provider (plan §4.30).

    No real provider calls are exposed through the Phase 4 public API. This is
    the contract stub the developer/tests use to verify wiring.
    """
    from app.models.employee import AIEmployee
    from app.modules.ai.context import ContextBuilder
    from app.modules.ai.prompts import PromptAssembler

    employee = (
        db.query(AIEmployee)
        .filter(
            AIEmployee.organization_id == organization_id,
            AIEmployee.id == employee_id,
        )
        .one_or_none()
    )
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found"
        )
    config = effective_config(db, organization_id=organization_id, employee_id=employee_id)
    business_context = ContextBuilder(db).build(
        organization_id=organization_id, employee_id=employee_id
    )
    assembled = PromptAssembler().assemble(
        identity=employee.name or "AI employee",
        business_context=business_context,
        user_request=prompt,
        max_context_tokens=1_200,
    )
    return {
        "provider": config.provider,
        "model": config.model,
        "temperature": config.temperature,
        "max_tokens_per_request": config.max_tokens_per_request,
        "max_tokens_per_run": config.max_tokens_per_run,
        "max_retries": config.max_retries,
        "timeout_seconds": config.timeout_seconds,
        "daily_budget_usd": config.daily_budget_usd,
        "estimated_context_tokens": assembled.estimated_input_tokens,
        "context_characters": len(assembled.context_section),
        "operation": "echo",
    }


def list_usage(
    db: Session,
    *,
    organization_id: int,
    employee_id: int | None,
    limit: int,
) -> list[UsageRecord]:
    """Return usage rows for the tenant (optionally employee-scoped)."""
    if limit < 1 or limit > 200:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="limit must be 1..200"
        )
    query = db.query(UsageRecord).filter(UsageRecord.organization_id == organization_id)
    if employee_id is not None:
        query = query.filter(UsageRecord.ai_employee_id == employee_id)
    return (
        query.order_by(UsageRecord.created_at.desc(), UsageRecord.id.desc())
        .limit(limit)
        .all()
    )


def daily_budget(
    db: Session,
    *,
    organization_id: int,
    employee_id: int | None,
    config: AIEmployeeConfig,
) -> dict:
    """Today's org/employee spend + remaining budget (backend truth, no client).

    The ORGANIZATION ceiling is the hard upper bound across all employees
    (review decision 1); `employee_id` additionally surfaces the employee-level
    ceiling/spend. Spend = committed usage_records (canonical meter).
    """
    from app.models.identity import Organization
    from app.modules.ai.limits import LimitsEngine

    engine = LimitsEngine(db)

    org_row = (
        db.query(Organization).filter(Organization.id == organization_id).one()
    )
    org_budget = Decimal(str(org_row.ai_daily_budget_usd))
    org_spent = engine._committed_org_today(organization_id)  # noqa: SLF001

    payload: dict = {
        "organization_id": organization_id,
        "organization_daily_budget_usd": float(org_budget),
        "organization_spent_today_usd": float(org_spent),
    }
    if employee_id is not None:
        emp_budget = Decimal(str(config.daily_budget_usd))
        emp_spent = engine._committed_employee_today(organization_id, employee_id)  # noqa: SLF001
        remaining = max(emp_budget - emp_spent, Decimal("0"))
        payload.update(
            {
                "daily_budget_usd": float(emp_budget),
                "spent_today_usd": float(emp_spent),
                "remaining_today_usd": float(remaining),
                "employee_id": employee_id,
            }
        )
    else:
        remaining = max(org_budget - org_spent, Decimal("0"))
        payload.update(
            {
                "daily_budget_usd": float(org_budget),
                "spent_today_usd": float(org_spent),
                "remaining_today_usd": float(remaining),
                "employee_id": None,
            }
        )
    return payload


__all__ = [
    "daily_budget",
    "echo",
    "effective_config",
    "effective_policy",
    "list_models",
    "list_usage",
    "patch_config",
]
