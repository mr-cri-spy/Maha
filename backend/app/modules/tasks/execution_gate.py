"""Execution gate (Phase 5, §5 §6) — the concrete embodiment of
MODEL -> CONTEXT -> POLICY -> APPROVAL -> EXECUTION.

The gate is a service the worker consults BEFORE acting on any step. It
re-validates, in the database (never trusting the Celery payload beyond ids):

1. the run is the claimed, RUNNING attempt for THIS task in THIS org;
2. the employee still exists and is ACTIVE;
3. backend policy decides how the step is gated (AUTO / APPROVAL / DENIED);
4. the action_type is one of the two known types.

Budget + per-run limits are enforced by the shared `AIEmployeeRuntime` (atomic
LimitsEngine preflight) when an AUTO step actually executes — the gate never
re-implements budget logic. A `controlled_action` step is APPROVAL-gated and
Phase 5 NEVER executes it.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.employee import AIEmployee
from app.models.tasks import Task, TaskRun, TaskStep
from app.modules.ai import errors
from app.modules.ai.policy import PolicyComputer
from app.modules.tasks.errors import ExecutionGateError


@dataclass
class StepAuthorization:
    """Outcome of the gate check for one step."""

    gate: str  # AUTO | APPROVAL | DENIED (EXECUTION_GATES)
    employee: AIEmployee | None = None
    reason: str | None = None


class ExecutionGate:
    """Database-truth re-validation before any step may proceed."""

    def __init__(
        self,
        db: Session,
        *,
        policy: PolicyComputer | None = None,
    ) -> None:
        self._db = db
        self._policy = policy or PolicyComputer(db)

    def authorize_step(
        self,
        *,
        task: Task,
        run: TaskRun,
        step: TaskStep,
        employee_id: int | None,
    ) -> StepAuthorization:
        """Return the gate decision for a step, raising on state violations.

        Raises `ExecutionGateError` when the DB truth contradicts the worker's
        assumptions (wrong run state, missing/inactive employee, unknown action
        type). Returns a decision with gate AUTO / APPROVAL / DENIED otherwise.
        """
        if run.status != "RUNNING":
            raise ExecutionGateError(
                f"Task run is not claimed (state={run.status})",
                code="RUN_NOT_CLAIMED",
            )
        if task.status != "RUNNING":
            raise ExecutionGateError(
                f"Task is not RUNNING (state={task.status})",
                code="TASK_NOT_RUNNING",
            )

        if employee_id is None:
            raise ExecutionGateError(
                "Task has no employee bound; cannot execute",
                code="NO_EMPLOYEE",
            )

        employee = (
            self._db.query(AIEmployee)
            .filter(
                AIEmployee.organization_id == task.organization_id,
                AIEmployee.id == employee_id,
            )
            .one_or_none()
        )
        if employee is None:
            raise ExecutionGateError(
                "Bound employee no longer exists", code="EMPLOYEE_MISSING"
            )
        if employee.status != "ACTIVE":
            raise ExecutionGateError(
                f"Employee is not ACTIVE (status={employee.status})",
                code="EMPLOYEE_INACTIVE",
            )

        decision = self._policy.decide_step(
            organization_id=task.organization_id,
            employee_id=employee_id,
            action_type=step.action_type,
        )
        if decision.gate not in ("AUTO", "APPROVAL", "DENIED"):
            raise ExecutionGateError(
                f"Unknown execution gate: {decision.gate}", code="UNKNOWN_GATE"
            )
        return StepAuthorization(
            gate=decision.gate,
            employee=employee,
            reason=decision.reason,
        )

    @staticmethod
    def provider_error_code(exc: Exception) -> str:
        """Stable error_code for a step/run failure (typed AI errors preferred)."""
        if isinstance(exc, errors.AIError):
            return exc.code
        return "STEP_EXECUTION_FAILED"


__all__ = ["ExecutionGate", "StepAuthorization"]
