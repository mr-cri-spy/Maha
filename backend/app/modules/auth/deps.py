"""Authentication & authorization dependencies.

Identity is verified from the Supabase access token (D-AUTH). Authorization is
always derived from our database: organization membership and role come from
`organization_members`, never from the client request. Unknown organizations
return 404 (not 403) so tenants cannot be enumerated (D-AUTH).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.models.identity import User
from app.models.roles import has_role
from app.modules.audit.service import record_audit
from app.modules.auth.security import InvalidTokenError, verify_access_token
from app.modules.organizations.service import is_member
from config.database import get_db
from config.logging import get_logger

logger = get_logger(__name__)

DBDep = Annotated[Session, Depends(get_db)]


class AuthenticatedUser:
    """Resolved internal user plus the token's auth subject."""

    def __init__(self, user: User, auth_subject: str) -> None:
        self.user = user
        self.auth_subject = auth_subject


def _bearer_token(
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """Extract the Bearer token, or raise 401 if absent/malformed."""
    if authorization is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token


def get_current_user(
    db: DBDep,
    token: Annotated[str, Depends(_bearer_token)],
    request: Request,
) -> AuthenticatedUser:
    """Verify the token and resolve/provision the internal user.

    A user row is created lazily on first sight of a valid Supabase identity
    (identity is from Supabase; the row is our local projection).
    """
    try:
        claims = verify_access_token(token)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    auth_subject = str(claims["sub"])
    user = db.query(User).filter(User.auth_subject == auth_subject).one_or_none()
    if user is None:
        user = _provision_user(db, claims)
        record_audit(
            db,
            action="user.created",
            resource_type="user",
            resource_id=str(user.id),
            user_id=user.id,
            auth_subject=auth_subject,
            request=request,
            details={"email": user.email},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled"
        )

    user.last_seen_at = datetime.now(UTC)
    db.commit()
    return AuthenticatedUser(user=user, auth_subject=auth_subject)


def _provision_user(db: Session, claims: dict) -> User:
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing email claim",
        )
    user = User(
        auth_subject=str(claims["sub"]),
        email=email,
        full_name=claims.get("full_name") or claims.get("name"),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


class OrgContext:
    """Authenticated user + resolved organization + role (from DB)."""

    def __init__(
        self, user: AuthenticatedUser, organization_id: int, role: str
    ) -> None:
        self.user = user
        self.organization_id = organization_id
        self.role = role

    @property
    def user_id(self) -> int:
        return self.user.user.id

    @property
    def auth_subject(self) -> str:
        return self.user.auth_subject

    def has_role(self, required: str) -> bool:
        return has_role(required, self.role)


def get_org_context(
    db: DBDep,
    current_user: CurrentUser,
    organization_id: int,
    request: Request,
) -> OrgContext:
    """Return the org context if `current_user` is a member, else 404.

    404 (rather than 403) deliberately avoids revealing that a tenant exists.
    """
    membership = is_member(db, user_id=current_user.user.id, organization_id=organization_id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found"
        )
    return OrgContext(
        user=current_user, organization_id=organization_id, role=membership.role
    )


OrgScoped = Annotated[OrgContext, Depends(get_org_context)]


def require_role(required: str) -> Callable[..., OrgContext]:
    """Return a dependency authorizing the caller only if role >= `required`."""

    def _check(context: OrgScoped) -> OrgContext:
        if not context.has_role(required):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return context

    return _check


OwnerScoped = Annotated[OrgContext, Depends(require_role("OWNER"))]
AdminOrOwnerScoped = Annotated[OrgContext, Depends(require_role("ADMIN"))]
ManagerScoped = Annotated[OrgContext, Depends(require_role("MANAGER"))]
MemberScoped = Annotated[OrgContext, Depends(require_role("MEMBER"))]
# Read-only access for every member, including VIEWER.
ViewerScoped = Annotated[OrgContext, Depends(require_role("VIEWER"))]
