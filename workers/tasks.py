"""MAHA Celery task catalogue root.

Each phase registers its job modules here: Phase 5 adds the Task Engine jobs
(`workers.plans_tasks`), Phase 6 adds the Knowledge jobs
(`workers.knowledge_tasks`). Keeping the catalogue imports together makes every
job available on the single `maha` app without a second Celery instance (§8).
"""

from workers.knowledge_tasks import crawl_source, ingest_document
from workers.knowledge_tasks import reconcile as knowledge_reconcile
from workers.plans_tasks import generate_plan, reconcile, run_task

__all__ = [
    "crawl_source",
    "generate_plan",
    "ingest_document",
    "knowledge_reconcile",
    "reconcile",
    "run_task",
]
