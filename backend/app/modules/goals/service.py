"""Goal service layer.

Goals are org-scoped; when an `employee_id` is supplied it must resolve to an
employee of the SAME organization (validated here, and enforced structurally by
the composite FK `fk_goals_org_employee` in the database).
"""

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base_repository import TenantRepository
from app.models.employee import AIEmployee
from app.models.goal import Goal
from app.modules.goals.schemas import (
    ensure_goal_priority,
    ensure_goal_source,
    ensure_goal_status,
)


def _invalid(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def list_goals(db: Session, *, organization_id: int) -> list[Goal]:
    return TenantRepository(db, Goal, organization_id).list()


def get_goal(db: Session, *, organization_id: int, goal_id: int) -> Goal:
    return TenantRepository(db, Goal, organization_id).get_or_404(goal_id)


def create_goal(
    db: Session, *, organization_id: int, created_by_user_id: int | None, values: dict
) -> Goal:
    try:
        ensure_goal_priority(values["priority"])
        ensure_goal_status(values["status"])
        ensure_goal_source(values["source"])
    except ValueError as exc:
        raise _invalid(exc) from exc
    _ensure_employee_in_org(db, organization_id, values.get("employee_id"))
    repo = TenantRepository(db, Goal, organization_id)
    try:
        return repo.create(created_by_user_id=created_by_user_id, **values)
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Duplicate goal"
        ) from exc


def update_goal(
    db: Session, *, organization_id: int, goal_id: int, values: dict
) -> Goal:
    try:
        if "priority" in values:
            ensure_goal_priority(values["priority"])
        if "status" in values:
            ensure_goal_status(values["status"])
        if "source" in values:
            ensure_goal_source(values["source"])
    except ValueError as exc:
        raise _invalid(exc) from exc
    if "employee_id" in values:
        _ensure_employee_in_org(db, organization_id, values.get("employee_id"))
    repo = TenantRepository(db, Goal, organization_id)
    try:
        return repo.update(goal_id, **values)
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Duplicate goal"
        ) from exc


def delete_goal(db: Session, *, organization_id: int, goal_id: int) -> None:
    TenantRepository(db, Goal, organization_id).delete(goal_id)


def _ensure_employee_in_org(
    db: Session, organization_id: int, employee_id: int | None
) -> None:
    """404 if the employee_id (when provided) is not in this org."""
    if employee_id is None:
        return
    TenantRepository(db, AIEmployee, organization_id).get_or_404(employee_id)
