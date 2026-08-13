"""MAHA Phase 5 Celery jobs (plans.generate, tasks.run, tasks.reconcile).

The worker is the EXECUTOR, never the decision-maker (§8): each job carries
IDENTIFIERS only (organization_id + plan/task/run ids + the requesting user) and
re-validates membership, state, policy and budget IN the database before acting.
There is no worker-facing HTTP surface; jobs call the task-engine services
directly. A run row is always created BEFORE its job is enqueued, so duplicate
delivery re-attaches to the SAME run id via the CAS claim (never a duplicate
execution, §13 §14).
"""

import sys
from pathlib import Path

# Ensure the backend package is importable for the services (mirrors
# workers/celery_app.py; harmless when the API already has it on the path).
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from celery import Celery, shared_task
from sqlalchemy.orm import Session

from app.modules.tasks.plans_service import PlansService
from app.modules.tasks.reconcile import reconcile_system
from app.modules.tasks.task_engine import TaskEngine
from config.database import get_session_factory
from config.logging import get_logger

logger = get_logger(__name__)


def _session() -> Session:
    return get_session_factory()()  # type: ignore[no-any-return]


@shared_task(name="plans.generate", bind=True, max_retries=2, default_retry_delay=30)
def generate_plan(
    self: Celery,
    organization_id: int,
    plan_id: int,
    requested_by_user_id: int | None = None,
) -> None:
    """Run the planner for one DRAFT plan shell (gate 1, §5 §15)."""
    db = _session()
    try:
        PlansService(db, organization_id).run_generation(
            plan_id=plan_id,
            requested_by_user_id=requested_by_user_id,
        )
    except Exception as exc:
        logger.exception(
            "tasks.job.plans_generate_crashed",
            extra={"organization_id": organization_id, "plan_id": plan_id},
        )
        raise self.retry(exc=exc) from exc  # exhausted -> shell stays FAILED
    finally:
        db.close()


@shared_task(name="tasks.run", bind=True, max_retries=2, default_retry_delay=30)
def run_task(
    self: Celery,
    organization_id: int,
    task_id: int,
    run_id: int,
    run_number: int,
    requested_by_user_id: int | None = None,
) -> None:
    """Execute one claimed task_run (gates 3-4, §8 §14 §15)."""
    db = _session()
    try:
        TaskEngine(db).run(
            organization_id=organization_id,
            task_id=task_id,
            run_id=run_id,
            run_number=run_number,
            requested_by_user_id=requested_by_user_id,
        )
    except Exception as exc:
        logger.exception(
            "tasks.job.run_task_crashed",
            extra={
                "organization_id": organization_id,
                "task_id": task_id,
                "run_id": run_id,
                "run_number": run_number,
            },
        )
        raise self.retry(exc=exc) from exc
    finally:
        db.close()


@shared_task(name="tasks.reconcile", ignore_result=True)
def reconcile() -> None:
    """Beat sweep: stale RUNNING runs -> FAILED, crashed GENERATING plans -> FAILED."""
    db = _session()
    try:
        counts = reconcile_system(db)
        logger.info("tasks.job.reconcile_done", extra=counts)
    finally:
        db.close()
