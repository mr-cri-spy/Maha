"""MAHA Celery task catalogue root.

Each phase registers its job modules here: Phase 5 adds the Task Engine jobs
(`workers.plans_tasks`). Keeping the catalogue imports together makes every job
available on the single `maha` app without a second Celery instance (§8).
"""

from workers.plans_tasks import generate_plan, reconcile, run_task

__all__ = ["generate_plan", "reconcile", "run_task"]
