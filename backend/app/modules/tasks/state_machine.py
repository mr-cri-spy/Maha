"""Authoritative task-engine state machine (Phase 5, §4).

The ONLY place allowed to decide whether a status transition is legal. HTTP
routes and workers never set `status` directly; they compute the transition
through this module (or call the services that do). Every rule here mirrors the
plan's transition matrix (§4.5) and the DB CHECK constraints.

State sets (documented in `app/models/constants.py` and the plan §4):
- plans:   DRAFT -> APPROVED | REJECTED | SUPERSEDED (REJECTED/SUPERSEDED terminal)
- tasks:   PLANNED -> QUEUED -> RUNNING -> WAITING_APPROVAL -> DEFERRED
           plus COMPLETED / FAILED / CANCELLED (terminal)
- steps:   PENDING -> RUNNING -> WAITING_APPROVAL -> APPROVED (deferred)
           plus COMPLETED / FAILED / SKIPPED / CANCELLED
- runs:    QUEUED -> RUNNING -> COMPLETED | FAILED | CANCELLED

Note (D-PH5-GATE-APPROVED): a step reaching APPROVED means the HUMAN approved
the gate — the external action is deferred to Phase 9 and the step is NEVER
COMPLETED by Phase 5. The task holds DEFERRED while a deferred step exists.
"""

from __future__ import annotations

from app.modules.tasks.errors import PlanStateError, TaskStateError

# --- task transitions: (from, action) -> to -----------------------------
TASK_TRANSITIONS: dict[tuple[str, str], str] = {
    ("PLANNED", "queue"): "QUEUED",
    ("QUEUED", "claim"): "RUNNING",
    ("QUEUED", "cancel"): "CANCELLED",
    ("QUEUED", "fail"): "FAILED",
    ("RUNNING", "wait_approval"): "WAITING_APPROVAL",
    ("RUNNING", "complete"): "COMPLETED",
    ("RUNNING", "fail"): "FAILED",
    ("RUNNING", "cancel"): "CANCELLED",
    ("RUNNING", "defer"): "DEFERRED",
    ("WAITING_APPROVAL", "resume"): "RUNNING",
    ("WAITING_APPROVAL", "defer"): "DEFERRED",
    ("WAITING_APPROVAL", "cancel"): "CANCELLED",
    ("WAITING_APPROVAL", "fail"): "FAILED",
    ("FAILED", "retry"): "QUEUED",
    ("CANCELLED", "retry"): "QUEUED",
}

# --- plan transitions ----------------------------------------------------
PLAN_TRANSITIONS: dict[tuple[str, str], str] = {
    ("DRAFT", "approve"): "APPROVED",
    ("DRAFT", "reject"): "REJECTED",
    ("DRAFT", "supersede"): "SUPERSEDED",
    ("APPROVED", "supersede"): "SUPERSEDED",
}

# --- step transitions ----------------------------------------------------
STEP_TRANSITIONS: dict[tuple[str, str], str] = {
    ("PENDING", "start"): "RUNNING",
    ("RUNNING", "wait_approval"): "WAITING_APPROVAL",
    ("WAITING_APPROVAL", "approve"): "APPROVED",
    ("WAITING_APPROVAL", "reject"): "FAILED",
    ("RUNNING", "complete"): "COMPLETED",
    ("RUNNING", "fail"): "FAILED",
    ("PENDING", "skip"): "SKIPPED",
    ("PENDING", "cancel"): "CANCELLED",
    ("RUNNING", "cancel"): "CANCELLED",
}

# --- run transitions -----------------------------------------------------
RUN_TRANSITIONS: dict[tuple[str, str], str] = {
    ("QUEUED", "claim"): "RUNNING",
    ("QUEUED", "cancel"): "CANCELLED",
    ("QUEUED", "fail"): "FAILED",
    ("RUNNING", "complete"): "COMPLETED",
    ("RUNNING", "fail"): "FAILED",
    ("RUNNING", "cancel"): "CANCELLED",
}

# Statuses a cooperative goal/plan cancel cascade may move to CANCELLED.
TASK_CANCEL_TARGETS = ("PLANNED", "QUEUED", "RUNNING", "WAITING_APPROVAL", "DEFERRED")


def _apply(table: dict[tuple[str, str], str], entity: str, current: str, action: str) -> str:
    target = table.get((current, action))
    if target is None:
        raise TaskStateError(
            f"Illegal {entity} transition: {current} --{action}--> ?",
            code="ILLEGAL_TRANSITION",
        )
    return target


class StateMachine:
    """Stateless authoritative transition rules."""

    @staticmethod
    def transition_task(current: str, action: str) -> str:
        return _apply(TASK_TRANSITIONS, "task", current, action)

    @staticmethod
    def transition_plan(current: str, action: str) -> str:
        try:
            return _apply(PLAN_TRANSITIONS, "plan", current, action)
        except TaskStateError as exc:
            raise PlanStateError(exc.message, code=exc.code) from exc

    @staticmethod
    def transition_step(current: str, action: str) -> str:
        return _apply(STEP_TRANSITIONS, "task_step", current, action)

    @staticmethod
    def transition_run(current: str, action: str) -> str:
        return _apply(RUN_TRANSITIONS, "task_run", current, action)

    @staticmethod
    def task_cancel_target(status: str) -> str:
        """Return CANCELLED if `status` can be cooperatively cancelled."""
        if status not in TASK_CANCEL_TARGETS:
            raise TaskStateError(
                f"Cannot cancel task in state {status}", code="ILLEGAL_TRANSITION"
            )
        return "CANCELLED"


__all__ = [
    "PLAN_TRANSITIONS",
    "RUN_TRANSITIONS",
    "STEP_TRANSITIONS",
    "StateMachine",
    "TASK_CANCEL_TARGETS",
    "TASK_TRANSITIONS",
]
