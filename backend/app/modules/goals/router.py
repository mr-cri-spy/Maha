"""Goal API endpoints (Phase 3).

Goals are organization-scoped; reads open to all members (VIEWER+), writes
require MANAGER+. Optional `employee_id` must belong to the same org (enforced
by the service and the composite FK).
"""

from fastapi import APIRouter, Request, status

from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.auth.deps import DBDep, ManagerScoped, ViewerScoped
from app.modules.goals import service
from app.modules.goals.schemas import GoalCreate, GoalRead, GoalUpdate

router = APIRouter(prefix="/organizations/{organization_id}/goals", tags=["goals"])


@router.get("", response_model=list[GoalRead])
def list_goals(db: DBDep, context: ViewerScoped) -> object:
    """List the organization's goals."""
    return service.list_goals(db, organization_id=context.organization_id)


@router.post("", response_model=GoalRead, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Create a goal (optionally bound to an AI employee)."""
    goal = service.create_goal(
        db,
        organization_id=context.organization_id,
        created_by_user_id=context.user_id,
        values=payload.model_dump(exclude_unset=False),
    )
    record_audit(
        db,
        action=events.GOAL_CREATED,
        resource_type="goal",
        resource_id=str(goal.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"title": goal.title, "objective_type": goal.objective_type},
    )
    return goal


@router.get("/{goal_id}", response_model=GoalRead)
def get_goal(goal_id: int, db: DBDep, context: ViewerScoped) -> object:
    """Fetch a single goal within the tenant."""
    return service.get_goal(db, organization_id=context.organization_id, goal_id=goal_id)


@router.patch("/{goal_id}", response_model=GoalRead)
def update_goal(
    goal_id: int,
    payload: GoalUpdate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Update a goal (status transitions are recorded separately)."""
    goal = service.update_goal(
        db,
        organization_id=context.organization_id,
        goal_id=goal_id,
        values=payload.model_dump(exclude_unset=True),
    )
    record_audit(
        db,
        action=events.GOAL_UPDATED,
        resource_type="goal",
        resource_id=str(goal.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"title": goal.title},
    )
    return goal


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(
    goal_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Delete a goal."""
    service.delete_goal(db, organization_id=context.organization_id, goal_id=goal_id)
    record_audit(
        db,
        action=events.GOAL_DELETED,
        resource_type="goal",
        resource_id=str(goal_id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        outcome="deleted",
        details={"goal_id": goal_id},
    )
