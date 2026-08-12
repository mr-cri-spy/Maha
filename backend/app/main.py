"""MAHA FastAPI application factory (modular monolith).

Per Tech Stack §1 and Master §6-7. Builds the FastAPI app with security
middleware, logging, Sentry, and registered module routers.
"""

from fastapi import FastAPI

from app.modules.health.router import router as health_router
from config.logging import configure_logging, get_logger
from config.security import add_security_headers, configure_cors, validate_production_settings
from config.settings import get_settings

logger = get_logger(__name__)


def create_app() -> FastAPI:
    """Create and configure the MAHA FastAPI application."""
    settings = get_settings()
    configure_logging()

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

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    add_security_headers(app)
    configure_cors(app)

    app.include_router(health_router, tags=["health"])
    logger.info("Application created (environment=%s)", settings.environment)
    return app


app = create_app()
