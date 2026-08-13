"""Smoke tests for the Celery worker scaffold (workers/)."""

import sys
from pathlib import Path

WORKERS_DIR = Path(__file__).resolve().parent.parent.parent
if str(WORKERS_DIR) not in sys.path:
    sys.path.insert(0, str(WORKERS_DIR))


def test_celery_app_is_configured() -> None:
    from workers.celery_app import celery_app

    assert celery_app.main == "maha"
    assert celery_app.conf.task_time_limit == 600
    assert celery_app.conf.task_max_retries == 2


def test_tasks_module_imports_cleanly() -> None:
    import workers.tasks  # noqa: F401
