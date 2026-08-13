"""Typed Task Engine error taxonomy (Phase 5).

Every failure from the task engine carries a stable machine code so routers can
map it to an API response and the worker can store it as an `error_code`
without leaking internals. Codes are backend-owned; clients never provide them.
"""

from __future__ import annotations

from typing import Any


class TaskEngineError(Exception):
    """Base class for all task-engine errors."""

    code: str = "TASK_ENGINE_ERROR"
    http_status: int = 500

    def __init__(self, message: str, *, code: str | None = None) -> None:
        if code is not None:
            self.code = code
        super().__init__(message)
        self.message = message

    def as_dict(self) -> dict[str, Any]:
        """Serializable payload for API error responses."""
        return {"code": self.code, "message": self.message}


class TaskNotFoundError(TaskEngineError):
    """A task/plan/run was not found within the tenant (maps to 404)."""

    code = "TASK_NOT_FOUND"
    http_status = 404


class PlanStateError(TaskEngineError):
    """A plan transition was illegal (wrong status / not yet generated)."""

    code = "PLAN_STATE_ERROR"
    http_status = 409


class TaskStateError(TaskEngineError):
    """A task/step/run transition was illegal for its current state."""

    code = "TASK_STATE_ERROR"
    http_status = 409


class ApprovalDecisionError(TaskEngineError):
    """An approval decision was attempted twice or on a non-gated step."""

    code = "APPROVAL_DECISION_ERROR"
    http_status = 409


class ExecutionGateError(TaskEngineError):
    """The execution gate denied a step (policy/budget/state/employee)."""

    code = "EXECUTION_GATE_DENIED"
    http_status = 409


__all__ = [
    "ApprovalDecisionError",
    "ExecutionGateError",
    "PlanStateError",
    "TaskEngineError",
    "TaskNotFoundError",
    "TaskStateError",
]
