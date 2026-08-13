"""Tenant-scoped repositories for the Task Engine tables (Phase 5, §12).

Every access path applies the mandatory `organization_id` filter (structurally,
via `TenantRepository`) so cross-tenant reads/writes resolve to 404/no-op and
never leak (TR-01). The run-claim CAS and the task status CAS are the atomic
conditional updates that make duplicate Celery delivery and concurrent
cancellation/approval safe (§13, §14) — these are DB-level, not Python-level.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Query, Session

from app.db.base_repository import TenantRepository
from app.models.employee import AIEmployee
from app.models.tasks import Plan, Task, TaskRun, TaskStep
from app.modules.tasks.errors import TaskNotFoundError

_TERMINAL_PLAN_STATUSES = ("REJECTED", "SUPERSEDED")


def _rowcount(result: Any) -> int:
    return getattr(result, "rowcount", 0) or 0


class PlansRepository:
    """Org-scoped access to `plans`."""

    def __init__(self, db: Session, organization_id: int) -> None:
        self._db = db
        self.organization_id = organization_id
        self._repo = TenantRepository(db, Plan, organization_id)

    @property
    def query(self) -> Query:
        return self._repo.scoped_query()

    def get(self, plan_id: int) -> Plan | None:
        return self._repo.get(plan_id)

    def get_or_404(self, plan_id: int) -> Plan:
        plan = self.get(plan_id)
        if plan is None:
            raise TaskNotFoundError("Plan not found", code="PLAN_NOT_FOUND")
        return plan

    def live_for_goal(self, goal_id: int) -> Plan | None:
        return (
            self.query.filter(Plan.goal_id == goal_id, Plan.status.notin_(_TERMINAL_PLAN_STATUSES))
            .order_by(Plan.id.desc())
            .first()
        )

    def list_all(self, *, goal_id: int | None = None, status: str | None = None) -> list[Plan]:
        q = self.query.order_by(Plan.id.desc())
        if goal_id is not None:
            q = q.filter(Plan.goal_id == goal_id)
        if status is not None:
            q = q.filter(Plan.status == status)
        return q.all()

    def create_shell(
        self,
        *,
        goal_id: int | None,
        employee_id: int | None,
        created_by_user_id: int | None,
        title: str,
    ) -> Plan:
        return self._repo.create(
            goal_id=goal_id,
            employee_id=employee_id,
            created_by_user_id=created_by_user_id,
            title=title,
            status="DRAFT",
            generation_status="PENDING",
        )

    def update_shell(
        self,
        plan_id: int,
        *,
        generation_status: str,
        plan_json: dict[str, Any] | None = None,
        summary: str | None = None,
        generation_error: dict[str, Any] | None = None,
        generated_at: Any = None,
    ) -> Plan:
        plan = self.get_or_404(plan_id)
        plan.generation_status = generation_status
        if plan_json is not None:
            plan.plan_json = plan_json
        if summary is not None:
            plan.summary = summary
        if generation_error is not None:
            plan.generation_error = generation_error
        if generated_at is not None:
            plan.generated_at = generated_at
        self._db.commit()
        self._db.refresh(plan)
        return plan

    def cas_generation(self, plan_id: int, *, from_status: str, to_status: str) -> bool:
        """Conditional generation-progress transition (duplicate delivery safe)."""
        result = self._db.execute(
            update(Plan)
            .where(
                Plan.id == plan_id,
                Plan.organization_id == self.organization_id,
                Plan.generation_status == from_status,
            )
            .values(generation_status=to_status)
        )
        return _rowcount(result) == 1

    def set_status(self, plan_id: int, status: str, *, commit: bool = True) -> Plan:
        plan = self.get_or_404(plan_id)
        plan.status = status
        if commit:
            self._db.commit()
            self._db.refresh(plan)
        return plan


class TasksRepository:
    """Org-scoped access to `tasks` and their child steps."""

    def __init__(self, db: Session, organization_id: int) -> None:
        self._db = db
        self.organization_id = organization_id
        self._repo = TenantRepository(db, Task, organization_id)

    @property
    def query(self) -> Query:
        return self._repo.scoped_query()

    def get(self, task_id: int) -> Task | None:
        return self._repo.get(task_id)

    def get_or_404(self, task_id: int) -> Task:
        task = self.get(task_id)
        if task is None:
            raise TaskNotFoundError("Task not found", code="TASK_NOT_FOUND")
        return task

    def list_all(
        self,
        *,
        goal_id: int | None = None,
        employee_id: int | None = None,
        status: str | None = None,
        plan_id: int | None = None,
    ) -> list[Task]:
        q = self.query.order_by(Task.position.asc(), Task.id.asc())
        if goal_id is not None:
            q = q.filter(Task.goal_id == goal_id)
        if employee_id is not None:
            q = q.filter(Task.employee_id == employee_id)
        if status is not None:
            q = q.filter(Task.status == status)
        if plan_id is not None:
            q = q.filter(Task.plan_id == plan_id)
        return q.all()

    def for_plan_ordered(self, plan_id: int) -> list[Task]:
        """Plan tasks in dependency-safe order (deps are earlier positions)."""
        return (
            self.query.filter(Task.plan_id == plan_id)
            .order_by(Task.position.asc(), Task.id.asc())
            .all()
        )

    def materialize(
        self, *, plan: Plan, created_by_user_id: int | None, structured_tasks: list[Any]
    ) -> list[Task]:
        """Create task rows for an approved plan (transactional, idempotent).

        `structured_tasks` are `StructuredTask` objects from the validated
        `plan.plan_json`. Each row is created with the plan's goal/employee,
        its own `position`, and empty `depends_on`; dependencies are resolved
        to the newly-created task ids afterwards. The unique
        (organization_id, plan_id, position) constraint prevents duplicate
        rows if an approval is replayed.
        """
        created: list[Task] = []
        position_to_id: dict[int, int] = {}
        for structured in structured_tasks:
            task = Task(
                organization_id=self.organization_id,
                created_by_user_id=created_by_user_id,
                goal_id=plan.goal_id,
                plan_id=plan.id,
                employee_id=plan.employee_id,
                title=structured.title,
                description=structured.description,
                task_type=structured.task_type,
                priority=structured.priority,
                status="PLANNED",
                depends_on=[],
                position=structured.position,
            )
            self._db.add(task)
            self._db.flush()
            position_to_id[structured.position] = task.id
            created.append(task)
        # Resolve position-based dependencies to task ids (same plan -> same org).
        for structured in structured_tasks:
            task_row = position_to_id[structured.position]
            self._db.execute(
                update(Task)
                .where(
                    Task.id == task_row,
                    Task.organization_id == self.organization_id,
                )
                .values(
                    depends_on=[
                        position_to_id[d] for d in structured.depends_on if d in position_to_id
                    ]
                )
            )
        return created

    def insert_steps(self, task_id: int, steps: list[Any]) -> None:
        """Create step rows from validated `StructuredStep` objects."""
        for step in steps:
            self._db.add(
                TaskStep(
                    organization_id=self.organization_id,
                    task_id=task_id,
                    position=step.position,
                    action_type=step.action_type,
                    input_json=step.input,
                    status="PENDING",
                )
            )

    def steps(self, task_id: int) -> list[TaskStep]:
        return (
            self._db.query(TaskStep)
            .filter(TaskStep.organization_id == self.organization_id, TaskStep.task_id == task_id)
            .order_by(TaskStep.position.asc())
            .all()
        )

    def set_status_cas(self, task_id: int, *, from_status: str, to_status: str) -> bool:
        """Conditional task status transition (single writer wins, §14)."""
        result = self._db.execute(
            update(Task)
            .where(
                Task.id == task_id,
                Task.organization_id == self.organization_id,
                Task.status == from_status,
            )
            .values(status=to_status)
        )
        return _rowcount(result) == 1

    def cancel_cas(self, task_id: int, *, allowed: tuple[str, ...]) -> bool:
        """Cooperative cancel: conditional transition among `allowed` states."""
        result = self._db.execute(
            update(Task)
            .where(
                Task.id == task_id,
                Task.organization_id == self.organization_id,
                Task.status.in_(allowed),
            )
            .values(status="CANCELLED")
        )
        return _rowcount(result) == 1

    def reset_steps_for_retry(self, task_id: int) -> int:
        """Return interrupted steps to PENDING for a fresh attempt (§13).

        A retry starts from the next run number; steps knocked out by the
        failed/cancelled attempt (FAILED/SKIPPED/CANCELLED/WAITING_APPROVAL)
        AND a step left RUNNING by a worker that crashed mid-step (the reconcile
        sweep fails stale runs but only SKIPs PENDING steps, so the in-flight
        RUNNING step survives) are reset to PENDING with their execution
        artifacts cleared. Otherwise that orphaned RUNNING step would be
        silently skipped by the next walk and the completion guard would mark
        the task COMPLETED while a step is neither COMPLETED nor SKIPPED.
        COMPLETED and APPROVED-deferred steps keep their state (resume-friendly,
        and a human decision is never silently reset).
        """
        result = self._db.execute(
            update(TaskStep)
            .where(
                TaskStep.organization_id == self.organization_id,
                TaskStep.task_id == task_id,
                TaskStep.status.in_(
                    ("RUNNING", "FAILED", "SKIPPED", "CANCELLED", "WAITING_APPROVAL")
                ),
            )
            .values(
                status="PENDING",
                result_json=None,
                error_code=None,
                started_at=None,
                finished_at=None,
                approval_required=False,
                approval_decision=None,
                approval_requested_at=None,
                approval_decided_at=None,
                approved_by_user_id=None,
                execution_deferred=False,
            )
        )
        return _rowcount(result)


class RunsRepository:
    """Org-scoped access to `task_runs` (execution identity, §8, §13)."""

    def __init__(self, db: Session, organization_id: int) -> None:
        self._db = db
        self.organization_id = organization_id
        self._repo = TenantRepository(db, TaskRun, organization_id)

    @property
    def query(self) -> Query:
        return self._repo.scoped_query()

    def get(self, task_id: int, run_id: int) -> TaskRun | None:
        return (
            self.query.filter(TaskRun.id == run_id, TaskRun.task_id == task_id).one_or_none()
        )

    def get_or_404(self, task_id: int, run_id: int) -> TaskRun:
        run = self.get(task_id, run_id)
        if run is None:
            raise TaskNotFoundError("Task run not found", code="TASK_RUN_NOT_FOUND")
        return run

    def next_run_number(self, task_id: int) -> int:
        current = self._db.scalar(
            select(func.max(TaskRun.run_number)).where(
                TaskRun.organization_id == self.organization_id,
                TaskRun.task_id == task_id,
            )
        )
        return (current or 0) + 1

    def create(
        self,
        *,
        task_id: int,
        run_number: int,
        trigger: str,
    ) -> TaskRun:
        return self._repo.create(
            task_id=task_id,
            run_number=run_number,
            trigger=trigger,
            status="QUEUED",
        )

    def claim(self, task_id: int, run_id: int) -> bool:
        """Atomic QUEUED->RUNNING claim by run_id (idempotency anchor, §14).

        The rowcount is the CAS: a duplicate delivery for the same run_id sees
        RUNNING and loses the claim (it resolves to the SAME run, never a new
        one). `claimed_by` is set by the worker afterwards for observability.
        """
        result = self._db.execute(
            update(TaskRun)
            .where(
                TaskRun.id == run_id,
                TaskRun.task_id == task_id,
                TaskRun.organization_id == self.organization_id,
                TaskRun.status == "QUEUED",
            )
            .values(status="RUNNING", claimed_at=func.now())
        )
        return _rowcount(result) == 1

    def set_status_cas(
        self, task_id: int, run_id: int, *, from_status: str, to_status: str
    ) -> bool:
        result = self._db.execute(
            update(TaskRun)
            .where(
                TaskRun.id == run_id,
                TaskRun.task_id == task_id,
                TaskRun.organization_id == self.organization_id,
                TaskRun.status == from_status,
            )
            .values(status=to_status)
        )
        return _rowcount(result) == 1

    def list_for_task(self, task_id: int) -> list[TaskRun]:
        return (
            self.query.filter(TaskRun.task_id == task_id)
            .order_by(TaskRun.run_number.asc())
            .all()
        )

    def latest_for_task(self, task_id: int) -> TaskRun | None:
        return (
            self.query.filter(TaskRun.task_id == task_id)
            .order_by(TaskRun.run_number.desc(), TaskRun.id.desc())
            .first()
        )


class EmployeeRepository:
    """Org-scoped employee lookups used by the gate/engine."""

    def __init__(self, db: Session, organization_id: int) -> None:
        self._db = db
        self.organization_id = organization_id

    def get(self, employee_id: int) -> AIEmployee | None:
        return (
            self._db.query(AIEmployee)
            .filter(
                AIEmployee.organization_id == self.organization_id,
                AIEmployee.id == employee_id,
            )
            .one_or_none()
        )

    def primary_active(self) -> AIEmployee | None:
        return (
            self._db.query(AIEmployee)
            .filter(
                AIEmployee.organization_id == self.organization_id,
                AIEmployee.status == "ACTIVE",
                AIEmployee.is_primary.is_(True),
            )
            .first()
        )

    def any_active(self) -> AIEmployee | None:
        return (
            self._db.query(AIEmployee)
            .filter(
                AIEmployee.organization_id == self.organization_id,
                AIEmployee.status == "ACTIVE",
            )
            .order_by(AIEmployee.id.asc())
            .first()
        )


__all__ = [
    "EmployeeRepository",
    "PlansRepository",
    "RunsRepository",
    "TasksRepository",
]
