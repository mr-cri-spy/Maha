"""Task Engine API router (Phase 5 §9).

All endpoints are org-scoped under `/organizations/{organization_id}`; reads are
VIEWER+, every gate action is MANAGER+ (RBAC ladder from `auth/deps.py`). The
router is a thin transport: it resolves the tenant + role, calls the services,
and NEVER sets a status directly — all transitions go through the authoritative
`StateMachine` (§4.5). Cross-tenant lookups surface as 404 (never 403).
"""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.modules.auth.deps import DBDep, ManagerScoped, ViewerScoped
from app.modules.tasks.plans_service import PlansService
from app.modules.tasks.queue import enqueue_plan_generation
from app.modules.tasks.schemas import (
    PlanGenerateResult,
    PlanRead,
    PlanStartResult,
    RunRead,
    StepRead,
    TaskDetailRead,
    TaskQueueResult,
    TaskRead,
    TimelineEventRead,
)
from app.modules.tasks.tasks_service import TasksService

router = APIRouter(prefix="/organizations/{organization_id}", tags=["tasks"])


# --- plans -------------------------------------------------------------------
@router.post("/goals/{goal_id}/plans/generate", response_model=PlanGenerateResult)
def generate_plan(
    goal_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Gate 1 — create a DRAFT plan shell (generation_status=PENDING) + enqueue."""
    plans = PlansService(db, context.organization_id)
    plan, created = plans.generate_shell(
        goal_id=goal_id,
        created_by_user_id=context.user_id,
        request=request,
    )
    if created:
        enqueue_plan_generation(
            organization_id=context.organization_id,
            plan_id=plan.id,
            requested_by_user_id=context.user_id,
        )
    return PlanGenerateResult(plan_id=plan.id, generation_status=plan.generation_status)


@router.get("/plans", response_model=list[PlanRead])
def list_plans(
    db: DBDep,
    context: ViewerScoped,
    goal_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
) -> object:
    """List plans (filter goal_id / status); poll while generating here."""
    return PlansService(db, context.organization_id).list_all(
        goal_id=goal_id, status=status
    )


@router.get("/plans/{plan_id}", response_model=PlanRead)
def get_plan(plan_id: int, db: DBDep, context: ViewerScoped) -> object:
    """Plan detail incl. generation_status/error + the plan preview JSON."""
    return PlansService(db, context.organization_id).get(plan_id)


@router.post("/plans/{plan_id}/approve", response_model=PlanRead)
def approve_plan(
    plan_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Gate 2 — human approval: DRAFT->APPROVED + materialize PLANNED tasks."""
    return PlansService(db, context.organization_id).approve(
        plan_id=plan_id,
        acting_user_id=context.user_id,
        request=request,
    )


@router.post("/plans/{plan_id}/reject", response_model=PlanRead)
def reject_plan(
    plan_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Human rejection: DRAFT->REJECTED (regeneration allowed afterwards)."""
    return PlansService(db, context.organization_id).reject(
        plan_id=plan_id,
        acting_user_id=context.user_id,
        request=request,
    )


@router.post("/plans/{plan_id}/start", response_model=PlanStartResult)
def start_plan(
    plan_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Gate 3 — release every PLANNED task of an APPROVED plan (QUEUED runs)."""
    run_ids = PlansService(db, context.organization_id).start(
        plan_id=plan_id,
        acting_user_id=context.user_id,
        request=request,
    )
    return PlanStartResult(run_ids=run_ids)


# --- tasks -------------------------------------------------------------------
@router.get("/tasks", response_model=list[TaskRead])
def list_tasks(
    db: DBDep,
    context: ViewerScoped,
    goal_id: int | None = Query(default=None),
    employee_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    plan_id: int | None = Query(default=None),
) -> object:
    """List tasks (filter goal_id / employee_id / status / plan_id)."""
    return TasksService(db, context.organization_id).list_all(
        goal_id=goal_id,
        employee_id=employee_id,
        status=status,
        plan_id=plan_id,
    )


@router.get("/tasks/{task_id}", response_model=TaskDetailRead)
def get_task(task_id: int, db: DBDep, context: ViewerScoped) -> object:
    """Task detail + steps + latest run."""
    service = TasksService(db, context.organization_id)
    task = service.get(task_id)
    steps = [StepRead.model_validate(s) for s in service.steps(task_id)]
    latest = service.latest_run(task_id)
    return TaskDetailRead(
        **TaskRead.model_validate(task).model_dump(),
        steps=steps,
        latest_run=RunRead.model_validate(latest) if latest is not None else None,
    )


@router.get("/tasks/{task_id}/timeline", response_model=list[TimelineEventRead])
def task_timeline(task_id: int, db: DBDep, context: ViewerScoped) -> object:
    """Audit-derived task timeline (truthful operational states, §17)."""
    service = TasksService(db, context.organization_id)
    return [
        TimelineEventRead.model_validate(event) for event in service.timeline(task_id)
    ]


@router.get("/tasks/{task_id}/runs", response_model=list[RunRead])
def task_runs(task_id: int, db: DBDep, context: ViewerScoped) -> object:
    """Run history incl. per-attempt tokens/latency/cost."""
    service = TasksService(db, context.organization_id)
    return [RunRead.model_validate(r) for r in service.runs(task_id)]


@router.post("/tasks/{task_id}/queue", response_model=TaskQueueResult)
def queue_task(
    task_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Gate 3 (single) — QUEUED run (number 1) then enqueue."""
    run_id = TasksService(db, context.organization_id).queue(
        task_id=task_id,
        acting_user_id=context.user_id,
        request=request,
    )
    return TaskQueueResult(run_id=run_id)


@router.post("/tasks/{task_id}/cancel", status_code=204)
def cancel_task(
    task_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Cooperative cancel (§14) — worker closes at its step boundary."""
    TasksService(db, context.organization_id).cancel(
        task_id=task_id,
        acting_user_id=context.user_id,
        request=request,
    )


@router.post("/tasks/{task_id}/retry", response_model=TaskQueueResult)
def retry_task(
    task_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """New attempt (run_number+1) for FAILED/CANCELLED; idempotent (§13)."""
    run_id = TasksService(db, context.organization_id).retry(
        task_id=task_id,
        acting_user_id=context.user_id,
        request=request,
    )
    return TaskQueueResult(run_id=run_id)


@router.post("/tasks/{task_id}/approve", status_code=204)
def approve_step(
    task_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Gate 4 placeholder — step APPROVED (deferred); task resumes or DEFERS."""
    TasksService(db, context.organization_id).approve_step(
        task_id=task_id,
        acting_user_id=context.user_id,
        request=request,
    )


@router.post("/tasks/{task_id}/reject", status_code=204)
def reject_step(
    task_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> None:
    """Gate 4 placeholder — step FAILED (APPROVAL_REJECTED); task FAILED."""
    TasksService(db, context.organization_id).reject_step(
        task_id=task_id,
        acting_user_id=context.user_id,
        request=request,
    )


__all__ = ["router"]
