"""Durable enqueue helper (Phase 5 §8).

Jobs are registered on the ONE root Celery app (`workers.celery_app`, the
"maha" app) and dispatched here by name. A job payload carries IDENTIFIERS
only — `organization_id` plus the created plan/task/run ids and the requesting
user — never authorization, results, or configuration. The worker re-validates
everything in-DB before acting (executor, not decider, §8).

The run row is ALWAYS created before enqueue and its id is handed to Celery as
`run_id`; duplicate delivery re-attaches to the SAME run via the CAS claim
(§13 idempotency, §14 concurrency).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from config.settings import get_settings

_JOB_GENERATE_PLAN = "plans.generate"
_JOB_RUN_TASK = "tasks.run"

_TASK_NAMES = (_JOB_GENERATE_PLAN, _JOB_RUN_TASK)


def _repo_root() -> Path:
    """Locate the repository root (contains `workers/`) by walking up."""
    path = Path(__file__).resolve()
    for parent in path.parents:
        if (parent / "workers").is_dir():
            return parent
    return path.parents[4]


def _ensure_workers_importable() -> None:
    root = str(_repo_root())
    if root not in sys.path:
        sys.path.insert(0, root)


def _celery_app() -> Any:
    """Return the single root MAHA Celery app (lazy; import-guarded)."""
    try:
        from workers.celery_app import celery_app  # type: ignore[attr-defined]
    except ImportError:
        _ensure_workers_importable()
        from workers.celery_app import celery_app  # type: ignore[attr-defined]
    return celery_app


def _dispatch(name: str, payload: dict) -> None:
    if name not in _TASK_NAMES:
        raise ValueError(f"Unknown Phase 5 job: {name}")
    settings = get_settings()
    if settings.celery_task_always_eager:
        # Inline execution without a broker (tests/dev where Celery is off).
        _ensure_workers_importable()
        from workers.plans_tasks import generate_plan, run_task

        if name == _JOB_GENERATE_PLAN:
            generate_plan(**payload)
        else:
            run_task(**payload)
        return
    _celery_app().send_task(name, kwargs=payload)


def enqueue_plan_generation(
    *, organization_id: int, plan_id: int, requested_by_user_id: int | None
) -> None:
    """Enqueue the planner job for a DRAFT plan shell."""
    _dispatch(
        _JOB_GENERATE_PLAN,
        {
            "organization_id": organization_id,
            "plan_id": plan_id,
            "requested_by_user_id": requested_by_user_id,
        },
    )


def enqueue_task_run(
    *,
    organization_id: int,
    task_id: int,
    run_id: int,
    run_number: int,
    requested_by_user_id: int | None,
) -> None:
    """Enqueue a task execution job for an ALREADY-created QUEUED run."""
    _dispatch(
        _JOB_RUN_TASK,
        {
            "organization_id": organization_id,
            "task_id": task_id,
            "run_id": run_id,
            "run_number": run_number,
            "requested_by_user_id": requested_by_user_id,
        },
    )


__all__ = ["enqueue_plan_generation", "enqueue_task_run"]
