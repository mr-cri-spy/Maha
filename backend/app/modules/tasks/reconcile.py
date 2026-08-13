"""Reconciliation sweep (Phase 5 §8, §15) — system-wide, DB-truth.

A Celery-beat job that detects abandoned work WITHOUT ever racing a healthy
worker, because both writes are conditional (status-preconditioned) and only
lapsed leases are touched:

1. Runs: a RUNNING run whose `claimed_at` is older than `LEASE_STALE_SECONDS`
   (mirrors the Celery soft-time-limit margin) is failed with `RUN_STALE`; its
   task is failed RUNNING->FAILED. A task that is WAITING_APPROVAL/DEFERRED or
   already terminal is never touched. `claimed_at` is the lease — the worker
   renews it at each step boundary, so a live worker is never falsely felled.
2. Plans: a shell stuck in GENERATING (worker crash mid-generation) is marked
   FAILED with a generation_error (the lifecycle status is untouched, §15).

Every reconciliation is audited (`task_run.reconciled`, `task.failed`,
`plan.failed`) and counted for observability. QUEUED-but-never-claimed jobs
stay surfaced as QUEUED (manual re-queue) per D-PH5-REQUEUE.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.constants import LEASE_STALE_SECONDS
from app.models.tasks import Plan, Task, TaskRun, TaskStep
from app.modules.audit import events
from app.modules.audit.service import record_audit
from config.logging import get_logger

logger = get_logger(__name__)


def _rowcount(result: Any) -> int:
    return getattr(result, "rowcount", 0) or 0




def _actor(details: dict[str, Any]) -> dict[str, Any]:
    details["actor"] = "reconcile"
    return details


def reconcile_stale_runs(db: Session) -> int:
    """Fail RUNNING runs whose lease lapsed and reconcile their tasks."""
    cutoff = datetime.now(UTC) - timedelta(seconds=LEASE_STALE_SECONDS)
    stale = (
        db.query(TaskRun)
        .filter(TaskRun.status == "RUNNING", TaskRun.claimed_at < cutoff)
        .all()
    )
    reconciled = 0
    for run in stale:
        task = (
            db.query(Task)
            .filter(
                Task.organization_id == run.organization_id,
                Task.id == run.task_id,
            )
            .one_or_none()
        )
        if task is None or task.status in (
            "WAITING_APPROVAL",
            "DEFERRED",
            "COMPLETED",
            "FAILED",
            "CANCELLED",
        ):
            continue

        result = db.execute(
            update(TaskRun)
            .where(TaskRun.id == run.id, TaskRun.status == "RUNNING")
            .values(
                status="FAILED",
                error_code="RUN_STALE",
                finished_at=datetime.now(UTC),
            )
        )
        if _rowcount(result) != 1:
            continue  # another reconciler or the worker won the CAS
        result = db.execute(
            update(Task)
            .where(Task.id == task.id, Task.status == "RUNNING")
            .values(status="FAILED")
        )
        if _rowcount(result) != 1:
            continue
        db.execute(
            update(TaskStep)
            .where(
                TaskStep.organization_id == run.organization_id,
                TaskStep.task_id == task.id,
                TaskStep.status == "PENDING",
            )
            .values(status="SKIPPED")
        )
        db.commit()
        record_audit(
            db,
            action=events.TASK_RUN_RECONCILED,
            resource_type="task_run",
            resource_id=str(run.id),
            organization_id=run.organization_id,
            user_id=None,
            details=_actor(
                {
                    "task_id": task.id,
                    "run_number": run.run_number,
                    "error_code": "RUN_STALE",
                }
            ),
        )
        record_audit(
            db,
            action=events.TASK_FAILED,
            resource_type="task",
            resource_id=str(task.id),
            organization_id=run.organization_id,
            user_id=None,
            details=_actor({"error_code": "RUN_STALE", "from": "RUNNING", "to": "FAILED"}),
        )
        db.commit()
        reconciled += 1
        logger.warning(
            "tasks.reconcile.stale_run",
            extra={
                "organization_id": run.organization_id,
                "task_id": task.id,
                "run_id": run.id,
            },
        )
    return reconciled


def reconcile_stale_plans(db: Session) -> int:
    """Mark planner shells crashed mid-generation (GENERATING) as FAILED."""
    cutoff = datetime.now(UTC) - timedelta(seconds=LEASE_STALE_SECONDS)
    stale = (
        db.query(Plan)
        .filter(Plan.generation_status == "GENERATING", Plan.updated_at < cutoff)
        .all()
    )
    reconciled = 0
    for plan in stale:
        result = db.execute(
            update(Plan)
            .where(
                Plan.id == plan.id,
                Plan.organization_id == plan.organization_id,
                Plan.generation_status == "GENERATING",
            )
            .values(
                generation_status="FAILED",
                generation_error={
                    "code": "PLAN_GENERATION_STALE",
                    "message": "Planner job lapsed its lease",
                    "error_type": "ReconcileStalePlan",
                },
                generated_at=datetime.now(UTC),
            )
        )
        if _rowcount(result) != 1:
            continue
        db.commit()
        record_audit(
            db,
            action=events.PLAN_FAILED,
            resource_type="plan",
            resource_id=str(plan.id),
            organization_id=plan.organization_id,
            user_id=None,
            details=_actor(
                {
                    "generation_status": "FAILED",
                    "error_code": "PLAN_GENERATION_STALE",
                }
            ),
        )
        db.commit()
        reconciled += 1
    return reconciled


def reconcile_system(db: Session) -> dict[str, int]:
    """Run all reconciliation sweeps; returns counts for observability."""
    runs = reconcile_stale_runs(db)
    plans = reconcile_stale_plans(db)
    return {"stale_runs": runs, "stale_plans": plans}


__all__ = [
    "reconcile_stale_plans",
    "reconcile_stale_runs",
    "reconcile_system",
]
