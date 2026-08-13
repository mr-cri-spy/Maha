"""Business profile API endpoints (Phase 3).

One profile per organization; reads open to all members (VIEWER+), writes
require MANAGER+. The organization comes from the resolved org context, never
from client input.
"""

from fastapi import APIRouter, Request, status

from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.auth.deps import DBDep, ManagerScoped, ViewerScoped
from app.modules.business import service
from app.modules.business.schemas import (
    BusinessProfileCreate,
    BusinessProfileRead,
    BusinessProfileUpdate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["business-profile"])


@router.get(
    "/business-profile", response_model=BusinessProfileRead
)
def get_business_profile(
    db: DBDep, context: ViewerScoped
) -> object:
    """Fetch the organization's business profile (read-only)."""
    return service.get_profile_or_404(db, context.organization_id)


@router.put(
    "/business-profile",
    response_model=BusinessProfileRead,
    status_code=status.HTTP_201_CREATED,
)
def create_business_profile(
    payload: BusinessProfileCreate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Create the organization's business profile (idempotent-by-409)."""
    profile = service.create_profile(
        db,
        organization_id=context.organization_id,
        created_by_user_id=context.user_id,
        values=payload.model_dump(exclude_unset=False),
    )
    record_audit(
        db,
        action=events.BUSINESS_PROFILE_CREATED,
        resource_type="business_profile",
        resource_id=str(profile.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"business_name": profile.business_name, "industry": profile.industry},
    )
    return profile


@router.patch(
    "/business-profile", response_model=BusinessProfileRead
)
def update_business_profile(
    payload: BusinessProfileUpdate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Partially update the organization's business profile."""
    profile = service.update_profile(
        db, organization_id=context.organization_id, values=payload.model_dump(exclude_unset=True)
    )
    record_audit(
        db,
        action=events.BUSINESS_PROFILE_UPDATED,
        resource_type="business_profile",
        resource_id=str(profile.id),
        organization_id=context.organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"business_name": profile.business_name},
    )
    return profile
