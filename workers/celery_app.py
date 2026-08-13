"""MAHA Celery application and task catalogue.

Registered task modules will be added in later phases (analytics collection,
document processing, social publishing, scheduled tasks). This scaffold wires
the broker/result backend from centralized settings.
"""

import sys
from pathlib import Path

# Ensure the backend package is importable for task modules.
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from celery import Celery  # noqa: E402

from config.logging import configure_logging  # noqa: E402
from config.settings import get_settings  # noqa: E402

settings = get_settings()
configure_logging(use_json=settings.is_production)

celery_app = Celery(
    "maha",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["workers.tasks"],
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


if __name__ == "__main__":
    celery_app.start()
