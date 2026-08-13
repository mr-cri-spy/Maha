"""AI employee API endpoints (Phase 3 + Phase 4 AI surfaces).

Employees and their policy registries (skills / tools / permissions) are
organization-scoped: the org comes from the resolved context, never the client.
Reads are open to all members (VIEWER+); writes require MANAGER+.

Phase 4 additions (plan §4.30): `effective-policy` read and `configuration`
PATCH for the AI Employee foundation, delegating to the AI module.
"""

from fastapi import APIRouter, Request, status

from app.modules.ai import service as ai_service
from app.modules.ai.employee_config import AIEmployeeConfig
from app.modules.ai.schemas import AIConfigPatch, EffectivePolicyRead
from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.auth.deps import DBDep, ManagerScoped, ViewerScoped
from app.modules.employees import service
from app.modules.employees.schemas import (
    AIEmployeeCreate,
    AIEmployeeRead,
    AIEmployeeUpdate,
    EmployeePermissionCreate,
    EmployeePermissionRead,
    EmployeeSkillCreate,
    EmployeeSkillRead,
    EmployeeToolCreate,
    EmployeeToolRead,
)

router = APIRouter(prefix="/organizations/{organization_id}/employees", tags=["ai-employees"])


@router.get("", response_model=list[AIEmployeeRead])
def list_employees(db: DBDep, context: ViewerScoped) -> object:
    """List the organization's AI employees (read-only)."""
    return service.list_employees(db, organization_id=context.organization_id)


@router.post("", response_model=AIEmployeeRead, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: AIEmployeeCreate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Create an AI employee (e.g. onboarding Maya, D-04)."""
    employee = service.create_employee(
        db,
        organization_id=context.organization_id,
        created_by_user_id=context.user_id,
        values=payload.model_dump(),
    )
    record_audit(
        db,
        action=events.AI_EMPLOYEE_CREATED,
        resource_type="ai_employee",
        resource_id=str(employee.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"name": employee.name, "employee_type": employee.employee_type},
    )
    return employee


@router.get("/{employee_id}", response_model=AIEmployeeRead)
def get_employee(
    employee_id: int, db: DBDep, context: ViewerScoped
) -> object:
    """Fetch a single AI employee within the tenant."""
    return service.get_employee(
        db, organization_id=context.organization_id, employee_id=employee_id
    )


@router.patch("/{employee_id}", response_model=AIEmployeeRead)
def update_employee(
    employee_id: int,
    payload: AIEmployeeUpdate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Update an AI employee (status changes are recorded separately)."""
    employee = service.update_employee(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        values=payload.model_dump(exclude_unset=True),
    )
    record_audit(
        db,
        action=events.AI_EMPLOYEE_UPDATED,
        resource_type="ai_employee",
        resource_id=str(employee.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"name": employee.name},
    )
    return employee


@router.delete("/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_employee(
    employee_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Delete an AI employee (policy rows cascade)."""
    service.delete_employee(db, organization_id=context.organization_id, employee_id=employee_id)
    record_audit(
        db,
        action=events.AI_EMPLOYEE_DELETED,
        resource_type="ai_employee",
        resource_id=str(employee_id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        outcome="deleted",
        details={"employee_id": employee_id},
    )


# --- Skills -----------------------------------------------------------------
@router.get("/{employee_id}/skills", response_model=list[EmployeeSkillRead])
def list_skills(employee_id: int, db: DBDep, context: ViewerScoped) -> object:
    """List an employee's registered skills."""
    return service.list_skills(db, organization_id=context.organization_id, employee_id=employee_id)


@router.post(
    "/{employee_id}/skills", response_model=EmployeeSkillRead, status_code=status.HTTP_201_CREATED
)
def create_skill(
    employee_id: int,
    payload: EmployeeSkillCreate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Register a skill for an employee."""
    skill = service.create_skill(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        created_by_user_id=context.user_id,
        values=payload.model_dump(),
    )
    record_audit(
        db,
        action=events.EMPLOYEE_SKILL_CREATED,
        resource_type="employee_skill",
        resource_id=str(skill.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"employee_id": employee_id, "skill_key": skill.skill_key},
    )
    return skill


@router.delete("/{employee_id}/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_skill(
    employee_id: int,
    skill_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Remove a skill from an employee."""
    service.delete_skill(
        db, organization_id=context.organization_id, employee_id=employee_id, skill_id=skill_id
    )
    record_audit(
        db,
        action=events.EMPLOYEE_SKILL_DELETED,
        resource_type="employee_skill",
        resource_id=str(skill_id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"employee_id": employee_id},
    )


# --- Tools ------------------------------------------------------------------
@router.get("/{employee_id}/tools", response_model=list[EmployeeToolRead])
def list_tools(employee_id: int, db: DBDep, context: ViewerScoped) -> object:
    """List an employee's tools."""
    return service.list_tools(db, organization_id=context.organization_id, employee_id=employee_id)


@router.post(
    "/{employee_id}/tools", response_model=EmployeeToolRead, status_code=status.HTTP_201_CREATED
)
def create_tool(
    employee_id: int,
    payload: EmployeeToolCreate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Register a tool with its risk classification."""
    tool = service.create_tool(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        created_by_user_id=context.user_id,
        values=payload.model_dump(),
    )
    record_audit(
        db,
        action=events.EMPLOYEE_TOOL_CREATED,
        resource_type="employee_tool",
        resource_id=str(tool.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={
            "employee_id": employee_id,
            "tool_key": tool.tool_key,
            "risk_level": tool.risk_level,
        },
    )
    return tool


@router.delete("/{employee_id}/tools/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tool(
    employee_id: int,
    tool_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Remove a tool from an employee."""
    service.delete_tool(
        db, organization_id=context.organization_id, employee_id=employee_id, tool_id=tool_id
    )
    record_audit(
        db,
        action=events.EMPLOYEE_TOOL_DELETED,
        resource_type="employee_tool",
        resource_id=str(tool_id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"employee_id": employee_id},
    )


# --- Permissions ------------------------------------------------------------
@router.get("/{employee_id}/permissions", response_model=list[EmployeePermissionRead])
def list_permissions(employee_id: int, db: DBDep, context: ViewerScoped) -> object:
    """List an employee's backend-owned permissions."""
    return service.list_permissions(
        db, organization_id=context.organization_id, employee_id=employee_id
    )


@router.post(
    "/{employee_id}/permissions",
    response_model=EmployeePermissionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_permission(
    employee_id: int,
    payload: EmployeePermissionCreate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Grant a permission to an employee."""
    permission = service.create_permission(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        created_by_user_id=context.user_id,
        values=payload.model_dump(),
    )
    record_audit(
        db,
        action=events.EMPLOYEE_PERMISSION_CREATED,
        resource_type="employee_permission",
        resource_id=str(permission.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={
            "employee_id": employee_id,
            "permission_key": permission.permission_key,
            "permission_type": permission.permission_type,
        },
    )
    return permission


@router.delete("/{employee_id}/permissions/{permission_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_permission(
    employee_id: int,
    permission_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Revoke a permission from an employee."""
    service.delete_permission(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        permission_id=permission_id,
    )
    record_audit(
        db,
        action=events.EMPLOYEE_PERMISSION_DELETED,
        resource_type="employee_permission",
        resource_id=str(permission_id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"employee_id": employee_id},
    )


# --- Effective policy (Phase 4; read-only surface, plan §4.30) ---------------
@router.get("/{employee_id}/effective-policy", response_model=EffectivePolicyRead)
def effective_policy(
    employee_id: int,
    db: DBDep,
    context: ViewerScoped,
) -> object:
    """Return the employee's effective policy + phase-4 decision (read-only)."""
    return ai_service.effective_policy(
        db, organization_id=context.organization_id, employee_id=employee_id
    )


# --- Configuration (Phase 4; validated PATCH, plan §4.30) --------------------
@router.patch("/{employee_id}/configuration", response_model=AIEmployeeConfig)
def patch_configuration(
    employee_id: int,
    payload: AIConfigPatch,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Update validated AI configuration fields (provider/model checked on write)."""
    config = ai_service.patch_config(
        db,
        organization_id=context.organization_id,
        employee_id=employee_id,
        values=payload.model_dump(exclude_unset=True),
    )
    record_audit(
        db,
        action=events.AI_CONFIG_UPDATED,
        resource_type="ai_employee",
        resource_id=str(employee_id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={
            "employee_id": employee_id,
            "fields": sorted(payload.model_dump(exclude_unset=True)),
        },
    )
    return config
