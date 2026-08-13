"""Audit-log tests (D-AUTH): security-relevant actions are recorded."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.identity import AuditLog, OrganizationMember, User


def _provision_user(db: Session, sub: str, email: str) -> User:
    user = User(auth_subject=sub, email=email, full_name=sub)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_org_creation_is_audited(
    client: TestClient, db: Session, auth_header
) -> None:
    response = client.post(
        "/api/v1/organizations",
        json={"name": "Acme", "slug": "acme"},
        headers=auth_header("alice"),
    )
    org_id = response.json()["id"]
    event = (
        db.query(AuditLog)
        .filter(AuditLog.event_type == "organization.created")
        .one()
    )
    assert event.organization_id == org_id
    assert event.outcome == "success"


def test_first_login_provisions_and_audits_user(
    client: TestClient, db: Session, auth_header
) -> None:
    client.get("/api/v1/me", headers=auth_header("bob"))
    user = db.query(User).filter(User.auth_subject == "bob").one()
    event = (
        db.query(AuditLog).filter(AuditLog.event_type == "user.created").one()
    )
    assert event.user_id == user.id
    assert event.actor_auth_subject == "bob"


def test_member_add_is_audited(
    client: TestClient, db: Session, auth_header
) -> None:
    org = client.post(
        "/api/v1/organizations",
        json={"name": "Acme", "slug": "acme"},
        headers=auth_header("alice"),
    ).json()
    bob = _provision_user(db, "bob", "bob@example.com")
    client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": bob.email, "role": "MEMBER"},
        headers=auth_header("alice"),
    )
    event = (
        db.query(AuditLog).filter(AuditLog.event_type == "member.added").one()
    )
    assert event.organization_id == org["id"]
    assert "bob@example.com" not in (event.details or "")


def test_member_role_change_is_audited(
    client: TestClient, db: Session, auth_header
) -> None:
    org = client.post(
        "/api/v1/organizations",
        json={"name": "Acme", "slug": "acme"},
        headers=auth_header("alice"),
    ).json()
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="MEMBER"
        )
    )
    db.commit()
    client.patch(
        f"/api/v1/organizations/{org['id']}/members/{bob.id}",
        json={"role": "ADMIN"},
        headers=auth_header("alice"),
    )
    event = (
        db.query(AuditLog)
        .filter(AuditLog.event_type == "member.role_updated")
        .one()
    )
    assert event.organization_id == org["id"]
