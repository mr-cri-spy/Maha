"""Shared setup helpers for Phase 3 tests.

Phase 3 entities are organization-scoped and gated by role; these helpers
provision the minimal scaffolding (org + owner + optionally a manager/viewer
and an AI employee) consistently across the API tests.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.employee import AIEmployee
from app.models.identity import OrganizationMember, User


def provision_user(db: Session, sub: str, email: str) -> User:
    user = User(auth_subject=sub, email=email, full_name=sub)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_org(client: TestClient, auth_header, *, sub: str, slug: str, name: str) -> dict:
    response = client.post(
        "/api/v1/organizations",
        json={"name": name, "slug": slug},
        headers=auth_header(sub),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def add_member(db: Session, *, organization_id: int, user: User, role: str) -> None:
    db.add(OrganizationMember(organization_id=organization_id, user_id=user.id, role=role))
    db.commit()


def create_employee(
    client: TestClient,
    auth_header,
    *,
    organization_id: int,
    sub: str = "owner",
    name: str = "Maya",
    **overrides,
) -> dict:
    payload = {
        "name": name,
        "employee_type": "MARKETING",
        "status": "ACTIVE",
        "autonomy_level": 2,
        "is_primary": True,
        **overrides,
    }
    response = client.post(
        f"/api/v1/organizations/{organization_id}/employees",
        json=payload,
        headers=auth_header(sub),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def employee_row(db: Session, *, organization_id: int, name: str = "Maya") -> AIEmployee:
    return (
        db.query(AIEmployee)
        .filter(
            AIEmployee.organization_id == organization_id,
            AIEmployee.name == name,
        )
        .one()
    )
