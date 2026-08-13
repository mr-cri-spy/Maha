"""AI employee service layer.

Employee + policy rows are tenant-scoped through `TenantRepository`, which
structurally forces the organization filter on every read/write. `is_primary`
mutations are guarded so only one primary employee can exist per org
(partial unique index also enforces this at the DB level).
"""

from typing import cast

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query, Session

from app.db.base_repository import TenantRepository
from app.models.employee import AIEmployee, EmployeePermission, EmployeeSkill, EmployeeTool
from app.modules.employees.schemas import (
    ensure_employee_status,
    ensure_employee_type,
    ensure_permission_type,
    ensure_risk_level,
)

_PolicyModelT = EmployeeSkill | EmployeeTool | EmployeePermission


def _invalid_enum(exc: ValueError) -> HTTPException:
    """Turn a schema-level enum violation into a 400 for the API."""
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _duplicate_key(exc: IntegrityError) -> HTTPException:
    """Turn a unique-constraint violation into a 409 for the API."""
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate key")


def _ensure_employee_in_org(db: Session, organization_id: int, employee_id: int) -> None:
    """404 if the policy's employee does not belong to this organization."""
    TenantRepository(db, AIEmployee, organization_id).get_or_404(employee_id)


def _clear_primary_flag(db: Session, organization_id: int, except_employee_id: int) -> None:
    """Demote any other primary employee in the org before re-assigning."""
    db.query(AIEmployee).filter(
        AIEmployee.organization_id == organization_id,
        AIEmployee.is_primary.is_(True),
        AIEmployee.id != except_employee_id,
    ).update({"is_primary": False}, synchronize_session="fetch")


def list_employees(db: Session, *, organization_id: int) -> list[AIEmployee]:
    return TenantRepository(db, AIEmployee, organization_id).list()


def get_employee(db: Session, *, organization_id: int, employee_id: int) -> AIEmployee:
    return TenantRepository(db, AIEmployee, organization_id).get_or_404(employee_id)


def create_employee(
    db: Session, *, organization_id: int, created_by_user_id: int | None, values: dict
) -> AIEmployee:
    try:
        ensure_employee_type(values["employee_type"])
        ensure_employee_status(values["status"])
    except ValueError as exc:
        raise _invalid_enum(exc) from exc
    if values.get("is_primary"):
        _clear_primary_flag(db, organization_id, except_employee_id=-1)
    repo = TenantRepository(db, AIEmployee, organization_id)
    try:
        return repo.create(created_by_user_id=created_by_user_id, **values)
    except IntegrityError as exc:
        raise _duplicate_key(exc) from exc


def update_employee(
    db: Session, *, organization_id: int, employee_id: int, values: dict
) -> AIEmployee:
    try:
        if "employee_type" in values:
            ensure_employee_type(values["employee_type"])
        if "status" in values:
            ensure_employee_status(values["status"])
    except ValueError as exc:
        raise _invalid_enum(exc) from exc
    if values.get("is_primary"):
        _clear_primary_flag(db, organization_id, except_employee_id=employee_id)
    repo = TenantRepository(db, AIEmployee, organization_id)
    try:
        return repo.update(employee_id, **values)
    except IntegrityError as exc:
        raise _duplicate_key(exc) from exc


def delete_employee(db: Session, *, organization_id: int, employee_id: int) -> None:
    TenantRepository(db, AIEmployee, organization_id).delete(employee_id)


def _policy_repo(
    db: Session, organization_id: int, model: type[_PolicyModelT]
) -> TenantRepository[_PolicyModelT]:
    return TenantRepository(db, model, organization_id)


def _policy_query(
    db: Session, organization_id: int, model: type[_PolicyModelT], employee_id: int
) -> Query:
    return (
        _policy_repo(db, organization_id, model)
        .scoped_query()
        .filter(model.employee_id == employee_id)
    )


def _policy_create(
    db: Session,
    *,
    model: type[_PolicyModelT],
    organization_id: int,
    employee_id: int,
    created_by_user_id: int | None,
    values: dict,
) -> _PolicyModelT:
    _ensure_employee_in_org(db, organization_id, employee_id)
    try:
        return TenantRepository(db, model, organization_id).create(
            employee_id=employee_id, created_by_user_id=created_by_user_id, **values
        )
    except IntegrityError as exc:
        raise _duplicate_key(exc) from exc


def _policy_delete(
    db: Session,
    *,
    model: type[_PolicyModelT],
    organization_id: int,
    employee_id: int,
    entity_id: int,
    label: str,
) -> None:
    row = (
        _policy_query(db, organization_id, model, employee_id)
        .filter(model.id == entity_id)
        .one_or_none()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} not found"
        )
    db.delete(row)
    db.commit()


# --- Skills -----------------------------------------------------------------
def create_skill(
    db: Session,
    *,
    organization_id: int,
    employee_id: int,
    created_by_user_id: int | None,
    values: dict,
) -> EmployeeSkill:
    return cast(
        EmployeeSkill,
        _policy_create(
            db,
            model=EmployeeSkill,
            organization_id=organization_id,
            employee_id=employee_id,
            created_by_user_id=created_by_user_id,
            values=values,
        ),
    )


def list_skills(db: Session, *, organization_id: int, employee_id: int) -> list[EmployeeSkill]:
    return _policy_query(db, organization_id, EmployeeSkill, employee_id).all()


def delete_skill(db: Session, *, organization_id: int, employee_id: int, skill_id: int) -> None:
    _policy_delete(
        db,
        model=EmployeeSkill,
        organization_id=organization_id,
        employee_id=employee_id,
        entity_id=skill_id,
        label="Skill",
    )


# --- Tools ------------------------------------------------------------------
def create_tool(
    db: Session,
    *,
    organization_id: int,
    employee_id: int,
    created_by_user_id: int | None,
    values: dict,
) -> EmployeeTool:
    try:
        ensure_risk_level(values["risk_level"])
    except ValueError as exc:
        raise _invalid_enum(exc) from exc
    return cast(
        EmployeeTool,
        _policy_create(
            db,
            model=EmployeeTool,
            organization_id=organization_id,
            employee_id=employee_id,
            created_by_user_id=created_by_user_id,
            values=values,
        ),
    )


def list_tools(db: Session, *, organization_id: int, employee_id: int) -> list[EmployeeTool]:
    return _policy_query(db, organization_id, EmployeeTool, employee_id).all()


def delete_tool(db: Session, *, organization_id: int, employee_id: int, tool_id: int) -> None:
    _policy_delete(
        db,
        model=EmployeeTool,
        organization_id=organization_id,
        employee_id=employee_id,
        entity_id=tool_id,
        label="Tool",
    )


# --- Permissions ------------------------------------------------------------
def create_permission(
    db: Session,
    *,
    organization_id: int,
    employee_id: int,
    created_by_user_id: int | None,
    values: dict,
) -> EmployeePermission:
    try:
        ensure_permission_type(values["permission_type"])
    except ValueError as exc:
        raise _invalid_enum(exc) from exc
    return cast(
        EmployeePermission,
        _policy_create(
            db,
            model=EmployeePermission,
            organization_id=organization_id,
            employee_id=employee_id,
            created_by_user_id=created_by_user_id,
            values=values,
        ),
    )


def list_permissions(
    db: Session, *, organization_id: int, employee_id: int
) -> list[EmployeePermission]:
    return _policy_query(db, organization_id, EmployeePermission, employee_id).all()


def delete_permission(
    db: Session, *, organization_id: int, employee_id: int, permission_id: int
) -> None:
    _policy_delete(
        db,
        model=EmployeePermission,
        organization_id=organization_id,
        employee_id=employee_id,
        entity_id=permission_id,
        label="Permission",
    )
