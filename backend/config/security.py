"""Security configuration: CORS, headers, and rate-limit primitives.

Per Master §12: CORS restrictions, security headers, rate limiting, and
defense in depth. Hardcoded secrets are never permitted; production secrets
must come from the secret manager / env.
"""

import secrets
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from config.settings import get_settings

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-XSS-Protection": "1; mode=block",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def configure_cors(app: FastAPI) -> None:
    """Apply CORS using the explicit allowlist from settings.

    Never use `allow_origins=["*"]` for credentialed requests. The default
    allows the local Next.js dev server only.
    """
    settings = get_settings()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )


def add_security_headers(app: FastAPI) -> None:
    """Apply a baseline set of security response headers to every response."""

    @app.middleware("http")
    async def security_headers_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for key, value in _SECURITY_HEADERS.items():
            response.headers[key] = value
        return response

def generate_secret_key() -> str:
    """Generate a cryptographically strong random secret (for local dev only)."""
    return secrets.token_urlsafe(48)


def validate_production_settings() -> list[str]:
    """Return a list of production-hardening issues.

    Called at startup in production so misconfiguration fails fast.
    """
    settings = get_settings()
    problems: list[str] = []
    if settings.secret_key == "change-me-in-production":
        problems.append("SECRET_KEY must be set to a strong value in production")
    if "*" in settings.cors_origin_list:
        problems.append("CORS allowlist must not contain '*' in production")
    if settings.debug:
        problems.append("DEBUG must be false in production")
    return problems
