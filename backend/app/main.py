"""MAHA FastAPI application factory (modular monolith).

Per Tech Stack §1 and Master §6-7. Builds the FastAPI app with security
middleware, logging, Sentry, and registered module routers.
"""

from fastapi import FastAPI

from app.modules.ai.router import router as ai_router
from app.modules.auth.router import router as auth_router
from app.modules.business.router import router as business_router
from app.modules.employees.router import router as employees_router
from app.modules.goals.router import router as goals_router
from app.modules.health.router import router as health_router
from app.modules.organizations.router import router as organizations_router
from config.logging import configure_logging, get_logger
from config.security import add_security_headers, configure_cors, validate_production_settings
from config.settings import get_settings

logger = get_logger(__name__)


def create_app() -> FastAPI:
    """Create and configure the MAHA FastAPI application."""
    settings = get_settings()
    configure_logging(use_json=settings.is_production)

    if settings.is_production:
        problems = validate_production_settings()
        if problems:
            # Fail fast on insecure production configuration.
            raise RuntimeError("Insecure production settings: " + "; ".join(problems))

    if settings.sentry_enabled:
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.environment,
            traces_sample_rate=settings.sentry_traces_sample_rate,
        )
        logger.info("Sentry enabled")

    # API docs are a reconnaissance aid; never expose them in production.
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    add_security_headers(app)
    configure_cors(app)

    # Health stays at the bare path; everything else lives under the API prefix.
    app.include_router(health_router, tags=["health"])
    app.include_router(auth_router, prefix=settings.api_v1_prefix)
    app.include_router(organizations_router, prefix=settings.api_v1_prefix)
    app.include_router(business_router, prefix=settings.api_v1_prefix)
    app.include_router(employees_router, prefix=settings.api_v1_prefix)
    app.include_router(goals_router, prefix=settings.api_v1_prefix)
    app.include_router(ai_router, prefix=settings.api_v1_prefix)
    logger.info("Application created (environment=%s)", settings.environment)
    return app


app = create_app()
