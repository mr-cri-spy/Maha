"""PlansService — plan lifecycle + goal-bound generation (Phase 5 §3 §5 §9).

Owns the PLAN plane: DRAFT shell + async generation (gate 1), human approval
that materializes PLANNED tasks (gate 2), reject/supersede, plan start that
releases every PLANNED task through a QUEUED run (gate 3). It talks to the model
ONLY through `AIEmployeeRuntime`/`PlannerAgent` (never a provider directly) and
never moves a plan status without the authoritative `StateMachine`.

Key invariants hold here:
- The model NEVER auto-approves: generation success/failure only moves
  `generation_status`; the plan lifecycle `status` stays DRAFT until a human
  approves (§5, §15).
- Approve is atomic: status flip + task/step materialization in ONE transaction;
  the unique (organization_id, plan_id, position) constraint makes a replayed
  approve a 409 (never duplicated rows, §13).
- One live plan per goal: re-generation supersedes the prior live plan
  (SUPERSEDED) before a new shell exists (partial unique index backstop).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employee import AIEmployee
from app.models.goal import Goal
from app.modules.ai import errors as ai_errors
from app.modules.ai.factory import build_gateway
from app.modules.ai.planner import PlannerAgent
from app.modules.ai.runtime import AIEmployeeRuntime
from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.tasks.errors import PlanStateError, TaskNotFoundError
from app.modules.tasks.queue import enqueue_task_run
from app.modules.tasks.repositories import (
    EmployeeRepository,
    PlansRepository,
    RunsRepository,
    TasksRepository,
)
from app.modules.tasks.schemas import StructuredPlan
from app.modules.tasks.state_machine import StateMachine
from config.logging import get_logger

logger = get_logger(__name__)


def _resolve_planner_employee(
    db: Session, *, organization_id: int, preferred_employee_id: int | None
) -> AIEmployee:
    """Find the ACTIVE employee that will generate/execute this plan.

    Preferred = goal-bound employee; fallback = org primary, then any active
    employee (Phase 5 scope: goal-bound plans only, §22 D-PH5-PLANS-GOAL).
    Raises a clear PlanStateError when the org has nobody ACTIVE.
    """
    employees = EmployeeRepository(db, organization_id)
    if preferred_employee_id is not None:
        candidate = employees.get(preferred_employee_id)
        if candidate is not None and candidate.status == "ACTIVE":
            return candidate
    candidate = employees.primary_active() or employees.any_active()
    if candidate is None:
        raise PlanStateError(
            "No ACTIVE AI employee is available to generate a plan",
            code="NO_ACTIVE_EMPLOYEE",
        )
    return candidate


def _safe_error(exc: Exception) -> dict[str, str]:
    """Map any exception to a safe {code, message, error_type} generation error."""
    code = exc.code if isinstance(exc, ai_errors.AIError) else "PLAN_GENERATION_FAILED"
    message = "AI generation failed" if code == "PLAN_GENERATION_FAILED" else str(exc)
    return {
        "code": code,
        "message": message[:2_000],
        "error_type": exc.__class__.__name__,
    }


class PlansService:
    """Org-scoped plan lifecycle operations (PlansService, §1)."""

    def __init__(self, db: Session, organization_id: int) -> None:
        self._db = db
        self._organization_id = organization_id
        self._plans = PlansRepository(db, organization_id)
        self._tasks = TasksRepository(db, organization_id)
        self._runs = RunsRepository(db, organization_id)

    # --- reads --------------------------------------------------------------
    def list_all(
        self, *, goal_id: int | None = None, status: str | None = None
    ) -> list[Any]:
        return self._plans.list_all(goal_id=goal_id, status=status)

    def get(self, plan_id: int) -> Any:
        return self._plans.get_or_404(plan_id)

    # --- gate 1: generation -------------------------------------------------
    def generate_shell(
        self,
        *,
        goal_id: int,
        created_by_user_id: int,
        request: Request | None = None,
    ) -> tuple[Any, bool]:
        """Create a DRAFT shell (generation_status=PENDING) and enqueue planner.

        Returns `(plan, created)` — `created=False` means a duplicate/concurrent
        generation attached to the existing live shell and must NOT re-enqueue.
        """
        goal = (
            self._db.query(Goal)
            .filter(
                Goal.organization_id == self._organization_id, Goal.id == goal_id
            )
            .one_or_none()
        )
        if goal is None:
            # 404 (never 409) so a goal id that exists in ANOTHER org cannot be
            # probed (cross-tenant identities must not be discoverable, TR-01).
            raise TaskNotFoundError("Goal not found", code="GOAL_NOT_FOUND")

        employee = _resolve_planner_employee(
            self._db,
            organization_id=self._organization_id,
            preferred_employee_id=goal.employee_id,
        )

        # One live plan per goal: supersede the previous live plan before the
        # new shell can be created (partial unique index is the backstop). The
        # transition is done through the authoritative StateMachine (§4.5).
        current = self._plans.live_for_goal(goal_id)
        if current is not None:
            target = StateMachine.transition_plan(current.status, "supersede")
            current.status = target
            record_audit(
                self._db,
                action=events.PLAN_SUPERSEDED,
                resource_type="plan",
                resource_id=str(current.id),
                organization_id=self._organization_id,
                user_id=created_by_user_id,
                request=request,
                details={"goal_id": goal_id, "superseded_by": "regeneration"},
            )

        shell = self._plans.create_shell(
            goal_id=goal_id,
            employee_id=employee.id,
            created_by_user_id=created_by_user_id,
            title=f"Plan for {goal.title}",
        )
        try:
            self._db.commit()
            self._db.refresh(shell)
        except IntegrityError as exc:
            self._db.rollback()
            self._db.expire_all()
            live = self._plans.live_for_goal(goal_id)
            if live is None:
                raise PlanStateError(
                    "Could not create a plan shell", code="PLAN_SHELL_CONFLICT"
                ) from exc
            record_audit(
                self._db,
                action=events.PLAN_CREATED,
                resource_type="plan",
                resource_id=str(live.id),
                organization_id=self._organization_id,
                user_id=created_by_user_id,
                request=request,
                details={"goal_id": goal_id, "reused": True},
            )
            return live, False

        record_audit(
            self._db,
            action=events.PLAN_CREATED,
            resource_type="plan",
            resource_id=str(shell.id),
            organization_id=self._organization_id,
            user_id=created_by_user_id,
            request=request,
            details={"goal_id": goal_id, "generation_status": "PENDING"},
        )
        return shell, True

    def run_generation(
        self, *, plan_id: int, requested_by_user_id: int | None
    ) -> None:
        """Worker entry for the planner job (executor, never decider, §8).

        CAS-claims PENDING→GENERATING so duplicate delivery of the same job
        resolves to the SAME plan (no second generation). On success it fills
        the shell (plan_json + summary + COMPLETED); on failure the shell
        REMAINS with generation_status=FAILED + generation_error. The plan
        lifecycle status NEVER moves (§5, §15)."""
        plan = self._plans.get(plan_id)
        if plan is None:
            return  # plan deleted -> nothing to do
        if not self._plans.cas_generation(
            plan_id, from_status="PENDING", to_status="GENERATING"
        ):
            return  # already claimed by another delivery / completed / failed
        self._db.commit()

        goal = (
            self._db.query(Goal)
            .filter(
                Goal.organization_id == self._organization_id,
                Goal.id == plan.goal_id,
            )
            .one_or_none()
        )
        if goal is None:
            self._fail_generation(plan_id, PlanStateError("Goal not found"))
            return

        try:
            employee = _resolve_planner_employee(
                self._db,
                organization_id=self._organization_id,
                preferred_employee_id=plan.employee_id,
            )
            if plan.employee_id != employee.id:
                plan.employee_id = employee.id
                self._db.commit()

            runtime = AIEmployeeRuntime(self._db, gateway=build_gateway())
            planner = PlannerAgent(self._db, runtime=runtime)
            result = planner.generate(
                organization_id=self._organization_id,
                employee_id=employee.id,
                goal=goal,
                user_id=requested_by_user_id,
            )
            plan.plan_json = result.structured.model_dump(mode="json")
            plan.summary = result.structured.summary
            plan.generation_status = "COMPLETED"
            plan.generated_at = datetime.now(UTC)
            self._db.commit()
            record_audit(
                self._db,
                action=events.PLAN_UPDATED,
                resource_type="plan",
                resource_id=str(plan_id),
                organization_id=self._organization_id,
                user_id=requested_by_user_id,
                details={
                    "generation_status": "COMPLETED",
                    "model": "planner",
                    "actor": "worker",
                },
            )
        except Exception as exc:  # noqa: BLE001 - worker must not die silently
            logger.warning(
                "tasks.planservice.generation_failed",
                extra={
                    "organization_id": self._organization_id,
                    "plan_id": plan_id,
                    "error_code": getattr(exc, "code", None) or "UNKNOWN",
                },
            )
            self._fail_generation(plan_id, exc)

    def _fail_generation(self, plan_id: int, exc: Exception) -> None:
        """Mark a DRAFT shell FAILED with generation_error (plan status unchanged)."""
        self._db.rollback()
        plan = self._plans.get(plan_id)
        if plan is None:
            return
        plan.generation_status = "FAILED"
        plan.generation_error = _safe_error(exc)
        plan.generated_at = datetime.now(UTC)
        self._db.commit()
        record_audit(
            self._db,
            action=events.PLAN_FAILED,
            resource_type="plan",
            resource_id=str(plan_id),
            organization_id=self._organization_id,
            user_id=None,
            details={
                "generation_status": "FAILED",
                "error_code": plan.generation_error["code"],
                "actor": "worker",
            },
        )

    # --- gate 2: approval (human only) --------------------------------------
    def approve(
        self,
        *,
        plan_id: int,
        acting_user_id: int,
        request: Request | None = None,
    ) -> Any:
        """Flip DRAFT→APPROVED and materialize PLANNED tasks atomically."""
        plan = self._plans.get_or_404(plan_id)
        if plan.generation_status != "COMPLETED" or not plan.plan_json:
            raise PlanStateError(
                "Plan has not finished generating", code="PLAN_NOT_GENERATED"
            )
        target = StateMachine.transition_plan(plan.status, "approve")  # 409 on repeat

        # Re-validate the STORED artifact before touching anything. Approval
        # must never materialize a plan whose persisted JSON no longer parses
        # (manually/corruptly altered after generation) — a controlled 409,
        # never an unhandled pydantic.ValidationError -> 500 (§5 gate 2).
        # Validation is NOT weakened: any deviation from the bounded shape is
        # still a denial, exactly as at generation time.
        try:
            structured = StructuredPlan.model_validate(plan.plan_json)
        except Exception as exc:  # noqa: BLE001 - pydantic.ValidationError (mirrors parse_structured_plan)
            raise PlanStateError(
                "Stored plan artifact is invalid; regenerate the plan",
                code="PLAN_JSON_INVALID",
            ) from exc
        self._validate_positions(structured)

        tasks = self._tasks.materialize(
            plan=plan,
            created_by_user_id=acting_user_id,
            structured_tasks=structured.tasks,
        )
        for structured_task in structured.tasks:
            task = next(t for t in tasks if t.position == structured_task.position)
            self._tasks.insert_steps(task.id, structured_task.steps)

        plan.status = target
        self._db.commit()
        self._db.refresh(plan)

        record_audit(
            self._db,
            action=events.PLAN_APPROVED,
            resource_type="plan",
            resource_id=str(plan.id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"materialized_tasks": len(tasks)},
        )
        for task in tasks:
            record_audit(
                self._db,
                action=events.TASK_CREATED,
                resource_type="task",
                resource_id=str(task.id),
                organization_id=self._organization_id,
                user_id=acting_user_id,
                request=request,
                details={"plan_id": plan.id, "status": "PLANNED"},
            )
        return plan

    @staticmethod
    def _validate_positions(structured: StructuredPlan) -> None:
        """Reject planner output whose dep edges are invalid (self-ref/absent)."""
        positions = {t.position for t in structured.tasks}
        for task in structured.tasks:
            for dep in task.depends_on:
                if dep == task.position or dep not in positions:
                    raise PlanStateError(
                        f"Task {task.position} depends on invalid position {dep}",
                        code="PLAN_DEPENDENCY_INVALID",
                    )

    def reject(
        self,
        *,
        plan_id: int,
        acting_user_id: int,
        request: Request | None = None,
    ) -> Any:
        """Human rejection: DRAFT→REJECTED (regeneration allowed afterwards)."""
        plan = self._plans.get_or_404(plan_id)
        target = StateMachine.transition_plan(plan.status, "reject")
        plan = self._plans.set_status(plan_id, target)
        record_audit(
            self._db,
            action=events.PLAN_REJECTED,
            resource_type="plan",
            resource_id=str(plan_id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"status": "REJECTED"},
        )
        return plan

    # --- gate 3: start every PLANNED task -----------------------------------
    def start(
        self,
        *,
        plan_id: int,
        acting_user_id: int,
        request: Request | None = None,
    ) -> list[int]:
        """Create a QUEUED run per PLANNED task (dependency-safe order) + enqueue.

        Tasks already released (QUEUED/RUNNING) or terminal are skipped, so a
        repeat start is a safe no-op for them and never creates a duplicate run
        (§13). Returns the run ids created."""
        plan = self._plans.get_or_404(plan_id)
        if plan.status != "APPROVED":
            raise PlanStateError(
                "Plan must be approved before it can start", code="PLAN_NOT_APPROVED"
            )
        run_ids: list[int] = []
        for task in self._tasks.for_plan_ordered(plan_id):
            if task.plan_id != plan_id or task.status != "PLANNED":
                continue
            if not self._tasks.set_status_cas(
                task.id, from_status="PLANNED", to_status="QUEUED"
            ):
                continue
            run = self._runs.create(
                task_id=task.id, run_number=1, trigger="PLAN_START"
            )
            enqueue_task_run(
                organization_id=self._organization_id,
                task_id=task.id,
                run_id=run.id,
                run_number=1,
                requested_by_user_id=acting_user_id,
            )
            run_ids.append(run.id)
            record_audit(
                self._db,
                action=events.TASK_QUEUED,
                resource_type="task",
                resource_id=str(task.id),
                organization_id=self._organization_id,
                user_id=acting_user_id,
                request=request,
                details={"run_id": run.id, "run_number": 1, "trigger": "PLAN_START"},
            )
        return run_ids


__all__ = ["PlansService", "_resolve_planner_employee", "_safe_error"]
