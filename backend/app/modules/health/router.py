"""Health and readiness endpoints (Settings §24)."""

import time
from typing import Any

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from config.database import get_engine
from config.settings import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: the application process is up and serving."""
    return {"status": "ok"}


@router.get("/ready")
def readiness(response: Response) -> dict[str, Any]:
    """Readiness: verify database, Redis, and required configuration.

    Does not expose connection strings or secrets in the payload.
    """
    settings = get_settings()
    checks: dict[str, str] = {}

    db_ok = False
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        checks["database"] = "unavailable"

    redis_ok = False
    try:
        import redis

        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2)
        redis_ok = bool(client.ping())
    except Exception:
        checks["redis"] = "unavailable"

    if db_ok:
        checks["database"] = "ok"
    if redis_ok:
        checks["redis"] = "ok"
    if settings.secret_key == "change-me-in-production":
        checks["config"] = "secret_key not set"

    ready = all(value == "ok" for value in checks.values())
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "not_ready",
        "checked_at": int(time.time()),
        "checks": checks,
    }
