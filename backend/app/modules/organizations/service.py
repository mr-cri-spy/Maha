"""Organization & membership service layer.

All tenant/role authority lives here, derived from the database. Every tenant-
owned row carries `organization_id` (Settings §14); all queries are scoped by
membership (Master §8).
"""

import re
from secrets import token_hex

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.identity import Organization, OrganizationMember, User
from app.models.roles import OWNER


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug[:80]


def _unique_slug(db: Session, candidate: str) -> str:
    if not candidate:
        candidate = "org"
    slug = candidate
    while db.query(Organization).filter(Organization.slug == slug).one_or_none():
        slug = f"{candidate}-{token_hex(3)}"
    return slug


def create_organization(
    db: Session, *, owner: User, name: str, slug: str | None = None
) -> Organization:
    final_slug: str
    if slug:
        final_slug = slug.strip().lower()
        if db.query(Organization).filter(Organization.slug == final_slug).one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Slug already in use"
            )
    else:
        final_slug = _unique_slug(db, _slugify(name))
    organization = Organization(name=name.strip(), slug=final_slug)
    db.add(organization)
    db.flush()
    membership = OrganizationMember(
        organization_id=organization.id, user_id=owner.id, role=OWNER
    )
    db.add(membership)
    db.commit()
    db.refresh(organization)
    return organization


def get_organization(db: Session, organization_id: int) -> Organization | None:
    return db.query(Organization).filter(Organization.id == organization_id).one_or_none()


def update_organization(
    db: Session, organization_id: int, *, name: str | None, slug: str | None
) -> Organization:
    organization = get_organization(db, organization_id)
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found"
        )
    if name is not None:
        organization.name = name.strip()
    if slug is not None and slug != organization.slug:
        existing = db.query(Organization).filter(Organization.slug == slug).one_or_none()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Slug already in use"
            )
        organization.slug = slug
    db.commit()
    db.refresh(organization)
    return organization


def list_user_organizations(db: Session, user_id: int) -> list[Organization]:
    return (
        db.query(Organization)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .filter(OrganizationMember.user_id == user_id)
        .order_by(Organization.name)
        .all()
    )


def list_user_memberships(db: Session, user_id: int) -> list[dict]:
    """Return (organization, role) pairs for the org switcher."""
    rows = (
        db.query(Organization, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .filter(OrganizationMember.user_id == user_id)
        .order_by(Organization.name)
        .all()
    )
    return [{"organization": org, "role": role} for org, role in rows]


def is_member(db: Session, *, user_id: int, organization_id: int) -> OrganizationMember | None:
    return (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == user_id,
            OrganizationMember.organization_id == organization_id,
        )
        .one_or_none()
    )


def list_members(db: Session, organization_id: int) -> list[dict]:
    rows = (
        db.query(User, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .filter(OrganizationMember.organization_id == organization_id)
        .order_by(OrganizationMember.role, User.email)
        .all()
    )
    return [
        {
            "user_id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": role,
        }
        for user, role in rows
    ]


def add_member(
    db: Session, *, organization_id: int, email: str, role: str, actor: User
) -> dict:
    email_norm = email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No user found for that email",
        )
    if user.id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are already a member of this organization",
        )
    if role == OWNER:
        # Ownership is only established at org creation (create_organization);
        # ADMIN-scoped callers must never be able to mint a co-owner.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Ownership cannot be granted"
        )
    existing = is_member(db, user_id=user.id, organization_id=organization_id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="User is already a member"
        )
    membership = OrganizationMember(
        organization_id=organization_id, user_id=user.id, role=role
    )
    db.add(membership)
    db.commit()
    return {
        "user_id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": role,
    }


def update_member_role(
    db: Session, *, organization_id: int, user_id: int, role: str
) -> dict:
    membership = is_member(db, user_id=user_id, organization_id=organization_id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Member not found"
        )
    if membership.role == OWNER or role == OWNER:
        # OWNER is immutable via this endpoint: neither granting it to someone
        # else nor changing/demoting the existing owner's role (that would let
        # an ADMIN strip the owner's status, which only remove_member guards
        # against today). Ownership transfer is out of scope for Phase 2.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Ownership cannot be changed"
        )
    membership.role = role
    db.commit()
    user = db.query(User).filter(User.id == user_id).one_or_none()
    return {
        "user_id": user_id,
        "email": user.email if user else "",
        "full_name": user.full_name if user else None,
        "role": role,
    }


def remove_member(db: Session, *, organization_id: int, user_id: int) -> None:
    membership = is_member(db, user_id=user_id, organization_id=organization_id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Member not found"
        )
    if membership.role == OWNER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The owner cannot be removed",
        )
    db.delete(membership)
    db.commit()
