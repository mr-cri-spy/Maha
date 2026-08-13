"""Organization and membership API endpoints (Phase 2).

Routes are org-scoped; membership/role is resolved from the DB by
`get_org_context`/`require_role` in `app.modules.auth.deps` (D-AUTH).
"""

from fastapi import APIRouter, HTTPException, Request, status

from app.models.identity import Organization
from app.modules.audit.service import record_audit
from app.modules.auth.deps import (
    AdminOrOwnerScoped,
    CurrentUser,
    DBDep,
    MemberScoped,
)
from app.modules.organizations import service
from app.modules.organizations.schemas import (
    MemberAdd,
    MemberRead,
    MemberUpdate,
    OrganizationCreate,
    OrganizationRead,
    OrganizationUpdate,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("", response_model=OrganizationRead, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    db: DBDep,
    current_user: CurrentUser,
    request: Request,
) -> Organization:
    """Create an organization; the caller becomes its OWNER."""
    org = service.create_organization(
        db, owner=current_user.user, name=payload.name, slug=payload.slug
    )
    record_audit(
        db,
        action="organization.created",
        resource_type="organization",
        resource_id=str(org.id),
        organization_id=org.id,
        user_id=current_user.user.id,
        auth_subject=current_user.auth_subject,
        request=request,
        details={"slug": org.slug},
    )
    return org


@router.get("", response_model=list[OrganizationRead])
def list_organizations(db: DBDep, current_user: CurrentUser) -> list[Organization]:
    """List all organizations the caller belongs to (org switcher)."""
    return service.list_user_organizations(db, current_user.user.id)


@router.get("/{organization_id}", response_model=OrganizationRead)
def get_organization(
    organization_id: int, db: DBDep, context: MemberScoped
) -> Organization:
    org = service.get_organization(db, organization_id)
    if org is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found"
        )
    return org


@router.patch("/{organization_id}", response_model=OrganizationRead)
def update_organization(
    organization_id: int,
    payload: OrganizationUpdate,
    request: Request,
    db: DBDep,
    context: AdminOrOwnerScoped,
) -> Organization:
    org = service.update_organization(
        db, organization_id, name=payload.name, slug=payload.slug
    )
    record_audit(
        db,
        action="organization.updated",
        resource_type="organization",
        resource_id=str(organization_id),
        organization_id=organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"name": org.name, "slug": org.slug},
    )
    return org


@router.get("/{organization_id}/members", response_model=list[MemberRead])
def list_members(
    organization_id: int, db: DBDep, context: MemberScoped
) -> list[dict]:
    return service.list_members(db, organization_id)


@router.post(
    "/{organization_id}/members",
    response_model=MemberRead,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    organization_id: int,
    payload: MemberAdd,
    request: Request,
    db: DBDep,
    context: AdminOrOwnerScoped,
) -> dict:
    user = service.add_member(
        db,
        organization_id=organization_id,
        email=payload.email,
        role=payload.role,
        actor=context.user.user,
    )
    record_audit(
        db,
        action="member.added",
        resource_type="membership",
        resource_id=str(organization_id),
        organization_id=organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"added_user_id": user["user_id"], "role": user["role"]},
    )
    return user


@router.patch("/{organization_id}/members/{user_id}", response_model=MemberRead)
def update_member(
    organization_id: int,
    user_id: int,
    payload: MemberUpdate,
    request: Request,
    db: DBDep,
    context: AdminOrOwnerScoped,
) -> dict:
    user = service.update_member_role(
        db, organization_id=organization_id, user_id=user_id, role=payload.role
    )
    record_audit(
        db,
        action="member.role_updated",
        resource_type="membership",
        resource_id=str(organization_id),
        organization_id=organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"target_user_id": user_id, "role": user["role"]},
    )
    return user


@router.delete(
    "/{organization_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    organization_id: int,
    user_id: int,
    request: Request,
    db: DBDep,
    context: AdminOrOwnerScoped,
) -> None:
    service.remove_member(db, organization_id=organization_id, user_id=user_id)
    record_audit(
        db,
        action="member.removed",
        resource_type="membership",
        resource_id=str(organization_id),
        organization_id=organization_id,
        user_id=context.user_id,
        auth_subject=context.auth_subject,
        request=request,
        details={"target_user_id": user_id},
    )
    return None
