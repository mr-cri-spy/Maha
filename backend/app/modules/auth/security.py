"""Supabase access-token verification (JWT, HS256).

Identity comes from Supabase Auth (D-AUTH); the backend verifies the access
token itself with the project JWT secret, then maps `sub` to an internal user.
All authorization (roles, membership, tenant isolation) happens downstream in
`app.modules.auth.deps` and is derived from our DB — never from the token.
"""

from typing import Any

import jwt

from config.settings import get_settings


class InvalidTokenError(Exception):
    """Raised when a Supabase access token cannot be verified."""


def verify_access_token(token: str) -> dict[str, Any]:
    """Verify a Supabase access token and return its decoded claims.

    Checks signature (HS256, project JWT secret), audience, issuer, and
    validity window (exp/iat with the configured leeway).
    """
    settings = get_settings()
    if not settings.supabase_jwt_secret:
        raise InvalidTokenError("Supabase JWT secret is not configured")

    try:
        claims = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience=settings.supabase_jwt_audience,
            issuer=settings.supabase_jwt_issuer or None,
            leeway=settings.auth_jwt_leeway_seconds,
            options={"require": ["exp", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc

    subject = claims.get("sub")
    if not subject:
        raise InvalidTokenError("Token missing subject claim")
    return claims
