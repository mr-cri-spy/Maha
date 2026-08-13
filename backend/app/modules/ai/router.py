"""AI module API router (plan §4.30; phase-4 surface).

Endpoints (all org-scoped, reads via role ladder; writes MANAGER+):
- GET  /organizations/{org_id}/ai/models           — model catalog (VIEWER+)
- GET  /organizations/{org_id}/ai/usage            — metering rows (MANAGER+)
- GET  /organizations/{org_id}/ai/budget           — today's budget readout (VIEWER+)
- POST /organizations/{org_id}/ai/echo             — dev-only config/context echo (MANAGER+)
  (Never a provider call; the public API has no real provider endpoints.)

Per plan §4.30 the employee-bound surfaces (effective-policy read, configuration
write) live on the employees router; the internal AIEmployeeRuntime stays
application-internal (used by later phases), NOT exposed here.
"""

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.modules.ai import service
from app.modules.ai.employee_config import AIEmployeeConfig
from app.modules.ai.schemas import (
    AIEchoRequest,
    AIEchoResult,
    DailyBudgetRead,
    ModelOptionRead,
    UsageRead,
)
from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.auth.deps import DBDep, ManagerScoped, ViewerScoped
from config.settings import get_settings

router = APIRouter(prefix="/organizations/{organization_id}/ai", tags=["ai"])


@router.get("/models", response_model=list[ModelOptionRead])
def list_models(context: ViewerScoped) -> object:
    """Public catalog of models reachable through the gateway."""
    return service.list_models()


@router.get("/usage", response_model=list[UsageRead])
def list_usage(
    db: DBDep,
    context: ManagerScoped,
    employee_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> object:
    """List metering rows for this organization (MANAGER+; optionally per employee)."""
    return service.list_usage(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        limit=limit,
    )


@router.get("/budget", response_model=DailyBudgetRead)
def get_budget(
    db: DBDep,
    context: ViewerScoped,
    employee_id: int | None = Query(default=None),
) -> object:
    """Today's spend + remaining budget (backend-truth; never client values)."""
    if employee_id is not None:
        config = service.effective_config(
            db, organization_id=context.organization_id, employee_id=employee_id
        )
    else:
        config = AIEmployeeConfig()
    return service.daily_budget(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        config=config,
    )


@router.post("/echo", response_model=AIEchoResult, status_code=status.HTTP_200_OK)
def echo(
    payload: AIEchoRequest,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
    employee_id: int = Query(description="Employee to echo validated config for."),
) -> object:
    """Dev-only: validated config + context assembly echo (NO provider call)."""
    if get_settings().is_production:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    result = service.echo(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        prompt=payload.prompt,
    )
    record_audit(
        db,
        action=events.AI_ECHO,
        resource_type="ai_employee",
        resource_id=str(employee_id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        outcome="success",
        details={"employee_id": employee_id, "operation": "echo"},
    )
    return result


__all__ = ["router"]
