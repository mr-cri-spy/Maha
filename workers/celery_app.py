"""MAHA Celery application and task catalogue.

Registered task modules grow with the phases (Phase 5 adds `workers.plans_tasks`
for plans.generate / tasks.run / tasks.reconcile). This scaffold wires the
broker/result backend from centralized settings and the reconciliation sweep
onto the existing beat schedule.
"""

import sys
from datetime import timedelta
from pathlib import Path

# Ensure the backend package is importable for task modules.
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from celery import Celery

from config.logging import configure_logging
from config.settings import get_settings

settings = get_settings()
configure_logging(use_json=settings.is_production)

celery_app = Celery(
    "maha",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["workers.tasks", "workers.plans_tasks", "workers.knowledge_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    # Hard per-task execution and retry limits (MCP Sec §16, Master §24).
    task_time_limit=600,
    task_soft_time_limit=540,
    task_default_retry_delay=30,
    task_max_retries=2,
)

# Beat: the reconciliation sweep (stale RUNNING -> FAILED, crashed GENERATING
# plans -> FAILED, stale knowledge PROCESSING/REINDEXING -> safe state). Runs
# `celery -A workers.celery_app:celery_app beat` in the worker roles (or
# `worker -B`); shipping no scheduler/calendar until Phase 8.
celery_app.conf.beat_schedule = {
    "reconcile-task-engine": {
        "task": "tasks.reconcile",
        "schedule": timedelta(seconds=60),
    },
    "reconcile-knowledge": {
        "task": "knowledge.reconcile",
        "schedule": timedelta(seconds=120),
    },
}


if __name__ == "__main__":
    celery_app.start()
