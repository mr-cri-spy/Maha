"""Identity & me endpoints (Phase 2)."""

from fastapi import APIRouter, Request

from app.models.identity import User
from app.modules.auth.deps import CurrentUser, DBDep
from app.modules.auth.schemas import OrganizationMembershipRead, UserRead
from app.modules.organizations.service import list_user_memberships

router = APIRouter(prefix="/me", tags=["auth"])


@router.get("", response_model=UserRead)
def me(current_user: CurrentUser) -> User:
    """Return the authenticated user's own identity."""
    return current_user.user


@router.get("/organizations", response_model=list[OrganizationMembershipRead])
def my_organizations(db: DBDep, current_user: CurrentUser) -> list[dict]:
    """Return the user's organizations with their role in each (org switcher)."""
    memberships = list_user_memberships(db, current_user.user.id)
    return [
        {"organization": org, "role": role} for org, role in memberships
    ]


@router.post("/refresh")
def refresh_session(_: Request, current_user: CurrentUser) -> dict:
    """Confirm the session is still valid (identity is re-verified by deps)."""
    return {"subject": current_user.auth_subject, "user_id": current_user.user.id}
