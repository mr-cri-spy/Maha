"""Business profile service layer.

The business profile is 1:1 with an organization, so CRUD is intentionally a
small, explicit surface (no generic repository needed). The organization is
always derived from the resolved request context (D-AUTH).
"""

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.business import BusinessProfile


def get_profile(db: Session, organization_id: int) -> BusinessProfile | None:
    """Return the org's profile, if one exists."""
    return (
        db.query(BusinessProfile)
        .filter(BusinessProfile.organization_id == organization_id)
        .one_or_none()
    )


def get_profile_or_404(db: Session, organization_id: int) -> BusinessProfile:
    """Return the profile or 404 (404 avoids leaking tenant existence)."""
    profile = get_profile(db, organization_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Business profile not found"
        )
    return profile


def create_profile(
    db: Session, *, organization_id: int, created_by_user_id: int | None, values: dict
) -> BusinessProfile:
    """Create the org's profile; 409 if one already exists."""
    if get_profile(db, organization_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A business profile already exists for this organization",
        )
    profile = BusinessProfile(
        organization_id=organization_id,
        created_by_user_id=created_by_user_id,
        **values,
    )
    db.add(profile)
    try:
        db.commit()
    except IntegrityError as exc:
        # Concurrent request won the create-race; the unique constraint on
        # organization_id is the actual guarantee, this check is just UX.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A business profile already exists for this organization",
        ) from exc
    db.refresh(profile)
    return profile


def update_profile(
    db: Session, *, organization_id: int, values: dict
) -> BusinessProfile:
    """Apply partial updates to the org's profile."""
    profile = get_profile_or_404(db, organization_id)
    for field, value in values.items():
        if field == "organization_id":
            continue  # never allow tenant reassignment
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    return profile
