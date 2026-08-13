"""Business profile endpoint tests (Phase 3): RBAC, 1:1 org, audit."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.identity import AuditLog
from tests.phase3_helpers import (
    add_member,
    create_org,
    provision_user,
)

ORG_SLUG = "bizco"


def _create_profile(
    client: TestClient,
    auth_header,
    organization_id: int,
    *,
    sub: str = "owner",
) -> dict:
    response = client.put(
        f"/api/v1/organizations/{organization_id}/business-profile",
        json={"business_name": "Acme Biz", "industry": "Marketing Services"},
        headers=auth_header(sub),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_create_profile_requires_auth(client: TestClient, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    response = client.put(
        f"/api/v1/organizations/{org['id']}/business-profile",
        json={"business_name": "Acme Biz", "industry": "Marketing Services"},
    )
    assert response.status_code == 401


def test_create_profile_201_and_get(client: TestClient, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    profile = _create_profile(client, auth_header, org["id"])

    assert profile["business_name"] == "Acme Biz"
    assert profile["organization_id"] == org["id"]
    assert profile["is_complete"] is False

    fetched = client.get(
        f"/api/v1/organizations/{org['id']}/business-profile",
        headers=auth_header("owner"),
    )
    assert fetched.status_code == 200
    assert fetched.json()["business_name"] == "Acme Biz"


def test_create_profile_duplicate_409(client: TestClient, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    _create_profile(client, auth_header, org["id"])
    response = client.put(
        f"/api/v1/organizations/{org['id']}/business-profile",
        json={"business_name": "Again", "industry": "Other"},
        headers=auth_header("owner"),
    )
    assert response.status_code == 409


def test_update_profile_patch(client: TestClient, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    _create_profile(client, auth_header, org["id"])

    response = client.patch(
        f"/api/v1/organizations/{org['id']}/business-profile",
        json={"website": "https://acme.example", "is_complete": True},
        headers=auth_header("owner"),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["website"] == "https://acme.example"
    assert body["is_complete"] is True


def test_profile_read_requires_membership(client: TestClient, db: Session, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    _create_profile(client, auth_header, org["id"])
    provision_user(db, "outsider", "outsider@example.com")

    response = client.get(
        f"/api/v1/organizations/{org['id']}/business-profile",
        headers=auth_header("outsider"),
    )
    assert response.status_code == 404


def test_viewer_can_read_but_not_write(client: TestClient, db: Session, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    _create_profile(client, auth_header, org["id"])
    viewer = provision_user(db, "viewer", "viewer@example.com")
    add_member(db, organization_id=org["id"], user=viewer, role="VIEWER")

    read = client.get(
        f"/api/v1/organizations/{org['id']}/business-profile",
        headers=auth_header("viewer"),
    )
    assert read.status_code == 200

    write = client.patch(
        f"/api/v1/organizations/{org['id']}/business-profile",
        json={"business_name": "Hijacked"},
        headers=auth_header("viewer"),
    )
    assert write.status_code == 403


def test_member_cannot_write_profile(client: TestClient, db: Session, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    member = provision_user(db, "member", "member@example.com")
    add_member(db, organization_id=org["id"], user=member, role="MEMBER")

    response = client.put(
        f"/api/v1/organizations/{org['id']}/business-profile",
        json={"business_name": "Nope", "industry": "Whatever"},
        headers=auth_header("member"),
    )
    assert response.status_code == 403


def test_manager_can_write_profile(client: TestClient, db: Session, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    manager = provision_user(db, "mgr", "mgr@example.com")
    add_member(db, organization_id=org["id"], user=manager, role="MANAGER")

    response = client.put(
        f"/api/v1/organizations/{org['id']}/business-profile",
        json={"business_name": "Acme Biz", "industry": "Consulting"},
        headers=auth_header("mgr"),
    )
    assert response.status_code == 201


def test_profile_cross_org_404(client: TestClient, db: Session, auth_header) -> None:
    create_org(client, auth_header, sub="alice", slug="orga", name="Org A")
    org_b = create_org(client, auth_header, sub="bob", slug="orgb", name="Org B")
    _create_profile(client, auth_header, org_b["id"], sub="bob")

    response = client.get(
        f"/api/v1/organizations/{org_b['id']}/business-profile",
        headers=auth_header("alice"),
    )
    assert response.status_code == 404


def test_create_profile_writes_audit(client: TestClient, db: Session, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug=ORG_SLUG, name="Acme Biz")
    _create_profile(client, auth_header, org["id"])

    events = (
        db.query(AuditLog)
        .filter(
            AuditLog.organization_id == org["id"],
            AuditLog.resource_type == "business_profile",
            AuditLog.event_type == "business_profile.created",
        )
        .all()
    )
    assert events
