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
    # Modern browsers use CSP for XSS mitigation; the legacy filter this
    # header enables is deprecated and can itself introduce vulnerabilities.
    # OWASP recommends explicitly disabling it rather than omitting it.
    "X-XSS-Protection": "0",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    # HSTS is only honored by browsers over HTTPS, so it is safe to send
    # unconditionally; production must always be served over TLS.
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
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
    if not settings.supabase_jwt_secret:
        problems.append("SUPABASE_JWT_SECRET must be set in production")
    if not settings.supabase_jwt_issuer:
        # Without an issuer, verify_access_token() skips issuer validation —
        # any token signed with the right secret is accepted regardless of
        # which Supabase project/environment issued it.
        problems.append("SUPABASE_JWT_ISSUER must be set in production")
    if settings.ai_default_provider == "openai" and not settings.openai_api_key:
        problems.append("OPENAI_API_KEY must be set in production when AI_DEFAULT_PROVIDER=openai")
    return problems
