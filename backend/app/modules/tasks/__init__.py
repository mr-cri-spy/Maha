"""Task Engine package (Phase 5 — EMP-01).

Contains the plan/task/step/run services, the authoritative StateMachine, the
ExecutionGate, the worker-facing TaskEngine, and the reconciliation sweep.

Access rules (constraints reminder): HTTP routes and workers never set `status`
directly — every transition goes through the authoritative `StateMachine`
(§4.5). All reads/writes are org-scoped through the repositories; cross-tenant
lookups surface as 404 and the queue is never treated as authorization (§12).
"""

from app.modules.tasks.errors import (
    ApprovalDecisionError,
    ExecutionGateError,
    PlanStateError,
    TaskEngineError,
    TaskNotFoundError,
    TaskStateError,
)

__all__ = [
    "ApprovalDecisionError",
    "ExecutionGateError",
    "PlanStateError",
    "TaskEngineError",
    "TaskNotFoundError",
    "TaskStateError",
]
