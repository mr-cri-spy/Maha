"""TasksService + StepsService + RunsService — task plane operations (Phase 5 §9).

Every release/gate action is a human (MANAGER+) action performed through the
authoritative `StateMachine`; the worker only re-validates in-DB. The API never
sets `status` directly (§4.5). Idempotency/concurrency anchors (§13 §14):

- queue: PLANNED -> QUEUED via conditional update, then a QUEUED run is created
  (run_number=1) and the job enqueued with the run id.
- retry: FAILED/CANCELLED -> QUEUED via conditional update, then a NEW run with
  run_number+1 (unique (org, task, run_number) backstop).
- cancel: cooperative conditional update across the cancellable statuses; a
  QUEUED (not yet claimed) run is cancelled directly, a RUNNING run is left for
  the worker to close at its step boundary (§14).
- approve/reject (placeholder, §6): ONE decider per gated step — a conditional
  update on approval_decision (NULL) wins, a second decision is a 409. APPROVED
  sets execution_deferred=true and the step NEVER becomes COMPLETED; the task
  resumes remaining ai_generate steps or holds DEFERRED (never COMPLETED while
  a deferred step exists, D-PH5-GATE-APPROVED).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.identity import AuditLog
from app.models.tasks import Task, TaskStep
from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.tasks.errors import ApprovalDecisionError, TaskStateError
from app.modules.tasks.queue import enqueue_task_run
from app.modules.tasks.repositories import RunsRepository, TasksRepository
from app.modules.tasks.state_machine import TASK_CANCEL_TARGETS, StateMachine

_RESUME_TRIGGER = "RETRY"  # release-back-to-queue for a continuation attempt


class TasksService:
    """Org-scoped task operations (TasksService + StepsService + RunsService)."""

    def __init__(self, db: Session, organization_id: int) -> None:
        self._db = db
        self._organization_id = organization_id
        self._tasks = TasksRepository(db, organization_id)
        self._runs = RunsRepository(db, organization_id)

    # --- reads --------------------------------------------------------------
    def list_all(
        self,
        *,
        goal_id: int | None = None,
        employee_id: int | None = None,
        status: str | None = None,
        plan_id: int | None = None,
    ) -> list[Any]:
        return self._tasks.list_all(
            goal_id=goal_id,
            employee_id=employee_id,
            status=status,
            plan_id=plan_id,
        )

    def get(self, task_id: int) -> Any:
        return self._tasks.get_or_404(task_id)

    def steps(self, task_id: int) -> list[Any]:
        task = self._tasks.get_or_404(task_id)
        return self._tasks.steps(task.id)

    def runs(self, task_id: int) -> list[Any]:
        task = self._tasks.get_or_404(task_id)
        return self._runs.list_for_task(task.id)

    def latest_run(self, task_id: int) -> Any | None:
        return self._runs.latest_for_task(task_id)

    def timeline(self, task_id: int) -> list[AuditLog]:
        """Audit-derived timeline for one task (§17): task + steps + runs events."""
        task = self._tasks.get_or_404(task_id)
        step_ids = {str(s.id) for s in self._tasks.steps(task.id)}
        run_ids = {str(r.id) for r in self._runs.list_for_task(task.id)}
        resource_ids = {str(task.id)} | step_ids | run_ids
        return (
            self._db.query(AuditLog)
            .filter(
                AuditLog.organization_id == self._organization_id,
                AuditLog.resource_type.in_(("task", "task_step", "task_run")),
                AuditLog.resource_id.in_(resource_ids),
            )
            .order_by(AuditLog.id.asc())
            .all()
        )

    # --- gate 3 (single) ----------------------------------------------------
    def queue(self, *, task_id: int, acting_user_id: int, request: Request | None = None) -> int:
        """Release one PLANNED task: QUEUED run (number 1) then enqueue (§9)."""
        task = self._tasks.get_or_404(task_id)
        target = StateMachine.transition_task(task.status, "queue")  # 409 otherwise
        if not self._tasks.set_status_cas(task.id, from_status=task.status, to_status=target):
            raise TaskStateError(
                "Task state changed concurrently; refresh and retry",
                code="TASK_STATE_CHANGED",
            )
        run = self._runs.create(task_id=task.id, run_number=1, trigger="MANUAL")
        enqueue_task_run(
            organization_id=self._organization_id,
            task_id=task.id,
            run_id=run.id,
            run_number=1,
            requested_by_user_id=acting_user_id,
        )
        record_audit(
            self._db,
            action=events.TASK_QUEUED,
            resource_type="task",
            resource_id=str(task.id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"run_id": run.id, "run_number": 1, "trigger": "MANUAL"},
        )
        return run.id

    def retry(self, *, task_id: int, acting_user_id: int, request: Request | None = None) -> int:
        """New attempt for FAILED/CANCELLED: QUEUED run (run_number+1) then enqueue."""
        task = self._tasks.get_or_404(task_id)
        target = StateMachine.transition_task(task.status, "retry")  # 409 otherwise
        if not self._tasks.set_status_cas(task.id, from_status=task.status, to_status=target):
            raise TaskStateError(
                "Task state changed concurrently; refresh and retry",
                code="TASK_STATE_CHANGED",
            )
        # Prepare the interrupted steps for a fresh attempt (new run number).
        self._tasks.reset_steps_for_retry(task.id)
        run_number = self._runs.next_run_number(task.id)
        run = self._runs.create(
            task_id=task.id, run_number=run_number, trigger="RETRY"
        )
        enqueue_task_run(
            organization_id=self._organization_id,
            task_id=task.id,
            run_id=run.id,
            run_number=run_number,
            requested_by_user_id=acting_user_id,
        )
        record_audit(
            self._db,
            action=events.TASK_RETRIED,
            resource_type="task",
            resource_id=str(task.id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"run_id": run.id, "run_number": run_number},
        )
        return run.id

    def cancel(self, *, task_id: int, acting_user_id: int, request: Request | None = None) -> None:
        """Cooperative cancel: conditional update over the cancellable statuses."""
        task = self._tasks.get_or_404(task_id)
        StateMachine.task_cancel_target(task.status)  # raises on terminal states
        if not self._tasks.cancel_cas(task_id=task.id, allowed=TASK_CANCEL_TARGETS):
            raise TaskStateError(
                "Task state changed concurrently; refresh and retry",
                code="TASK_STATE_CHANGED",
            )
        for run in self._runs.list_for_task(task.id):
            if run.status == "QUEUED":
                self._runs.set_status_cas(
                    task.id, run.id, from_status="QUEUED", to_status="CANCELLED"
                )
        self._db.commit()
        record_audit(
            self._db,
            action=events.TASK_CANCELLED,
            resource_type="task",
            resource_id=str(task_id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"status": "CANCELLED", "actor": "human"},
        )

    # --- gate 4: approval placeholder ---------------------------------------
    def _gated_step(self, task: Task) -> TaskStep:
        """The single WAITING_APPROVAL step of a task (service must find one)."""
        steps = [s for s in self._tasks.steps(task.id) if s.status == "WAITING_APPROVAL"]
        if not steps:
            raise TaskStateError(
                "Task has no step waiting for approval", code="NO_APPROVAL_PENDING"
            )
        return steps[0]

    def approve_step(
        self, *, task_id: int, acting_user_id: int, request: Request | None = None
    ) -> None:
        """Human approval of the gated step: APPROVED + deferred; task resumes/defers."""
        task = self._tasks.get_or_404(task_id)
        if task.status != "WAITING_APPROVAL":
            raise TaskStateError(
                f"Task is not waiting for approval (state={task.status})",
                code="TASK_NOT_WAITING_APPROVAL",
            )
        # Snapshot the validated precondition: a concurrent actor (or any
        # intermediate commit) may expire/reload the ORM object later, so the
        # transition target is computed from this snapshot, never from a reload.
        task_status = task.status
        step = self._gated_step(task)
        now = datetime.now(UTC)
        result = self._db.execute(
            update(TaskStep)
            .where(
                TaskStep.id == step.id,
                TaskStep.organization_id == self._organization_id,
                TaskStep.approval_decision.is_(None),
            )
            .values(
                status="APPROVED",
                approval_decision="APPROVED",
                approved_by_user_id=acting_user_id,
                approval_decided_at=now,
                execution_deferred=True,
            )
        )
        if (getattr(result, "rowcount", 0) or 0) != 1:
            raise ApprovalDecisionError(
                "Approval decision was already recorded for this step",
                code="APPROVAL_ALREADY_DECIDED",
            )

        # The task write is a CONDITIONAL transition from WAITING_APPROVAL: a
        # concurrent cancel (or any other actor) that already moved the task is
        # never overwritten by this approval. On conflict the whole decision
        # (step + task) is rolled back as a 409 (§14 cancellation race).
        remaining = [
            s
            for s in self._tasks.steps(task.id)
            if s.status == "PENDING"
        ]
        if remaining:
            # Resume: task RUNNING + a continuation QUEUED run, then enqueue.
            target = StateMachine.transition_task(task_status, "resume")
            if not self._tasks.set_status_cas(
                task.id, from_status="WAITING_APPROVAL", to_status=target
            ):
                self._db.rollback()
                raise TaskStateError(
                    "Task state changed concurrently; refresh and retry",
                    code="TASK_STATE_CHANGED",
                )
            self._db.commit()
            run_number = self._runs.next_run_number(task.id)
            run = self._runs.create(
                task_id=task.id, run_number=run_number, trigger=_RESUME_TRIGGER
            )
            enqueue_task_run(
                organization_id=self._organization_id,
                task_id=task.id,
                run_id=run.id,
                run_number=run_number,
                requested_by_user_id=acting_user_id,
            )
            record_audit(
                self._db,
                action=events.TASK_UPDATED,
                resource_type="task",
                resource_id=str(task.id),
                organization_id=self._organization_id,
                user_id=acting_user_id,
                request=request,
                details={"status": "RUNNING", "reason": "approval_resume"},
            )
            return

        target = StateMachine.transition_task(task_status, "defer")
        if not self._tasks.set_status_cas(
            task.id, from_status="WAITING_APPROVAL", to_status=target
        ):
            self._db.rollback()
            raise TaskStateError(
                "Task state changed concurrently; refresh and retry",
                code="TASK_STATE_CHANGED",
            )
        self._db.commit()
        record_audit(
            self._db,
            action=events.TASK_STATUS_CHANGED,
            resource_type="task",
            resource_id=str(task.id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"from": "WAITING_APPROVAL", "to": "DEFERRED"},
        )
        record_audit(
            self._db,
            action=events.TASK_STEP_APPROVED,
            resource_type="task_step",
            resource_id=str(step.id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={
                "task_id": task.id,
                "execution_deferred": True,
                "phase9": True,
            },
        )

    def reject_step(
        self, *, task_id: int, acting_user_id: int, request: Request | None = None
    ) -> None:
        """Human rejection: step FAILED (APPROVAL_REJECTED); task FAILED (§15)."""
        task = self._tasks.get_or_404(task_id)
        if task.status != "WAITING_APPROVAL":
            raise TaskStateError(
                f"Task is not waiting for approval (state={task.status})",
                code="TASK_NOT_WAITING_APPROVAL",
            )
        # Snapshot the validated precondition (see approve_step).
        task_status = task.status
        step = self._gated_step(task)
        now = datetime.now(UTC)
        result = self._db.execute(
            update(TaskStep)
            .where(
                TaskStep.id == step.id,
                TaskStep.organization_id == self._organization_id,
                TaskStep.approval_decision.is_(None),
            )
            .values(
                status="FAILED",
                approval_decision="REJECTED",
                approved_by_user_id=acting_user_id,
                approval_decided_at=now,
                error_code="APPROVAL_REJECTED",
            )
        )
        if (getattr(result, "rowcount", 0) or 0) != 1:
            raise ApprovalDecisionError(
                "Approval decision was already recorded for this step",
                code="APPROVAL_ALREADY_DECIDED",
            )
        # Conditional task transition (same cancellation-race guard as approve).
        target = StateMachine.transition_task(task_status, "fail")
        if not self._tasks.set_status_cas(
            task.id, from_status="WAITING_APPROVAL", to_status=target
        ):
            self._db.rollback()
            raise TaskStateError(
                "Task state changed concurrently; refresh and retry",
                code="TASK_STATE_CHANGED",
            )
        self._db.commit()
        record_audit(
            self._db,
            action=events.TASK_STEP_REJECTED,
            resource_type="task_step",
            resource_id=str(step.id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"task_id": task.id, "error_code": "APPROVAL_REJECTED"},
        )
        record_audit(
            self._db,
            action=events.TASK_FAILED,
            resource_type="task",
            resource_id=str(task.id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            request=request,
            details={"error_code": "APPROVAL_REJECTED"},
        )


__all__ = ["TasksService"]
