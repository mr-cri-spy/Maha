"""Organization & membership endpoint tests (RBAC + org creation)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.identity import OrganizationMember, User


def _create_org(
    client: TestClient,
    auth_header,
    sub: str = "owner-1",
    name: str = "Acme Inc",
    slug: str | None = None,
) -> dict:
    payload = {"name": name}
    if slug:
        payload["slug"] = slug
    response = client.post(
        "/api/v1/organizations", json=payload, headers=auth_header(sub)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _provision_user(db: Session, sub: str, email: str) -> User:
    user = User(auth_subject=sub, email=email, full_name=sub)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_create_organization_requires_auth(client: TestClient) -> None:
    response = client.post("/api/v1/organizations", json={"name": "Acme"})
    assert response.status_code == 401


def test_create_organization_assigns_owner(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header)
    assert org["name"] == "Acme Inc"
    assert "slug" in org and org["slug"]

    ownership = (
        db.query(OrganizationMember)
        .join(User, User.id == OrganizationMember.user_id)
        .filter(
            OrganizationMember.organization_id == org["id"],
            User.auth_subject == "owner-1",
        )
        .one()
    )
    assert ownership.role == "OWNER"


def test_create_organization_duplicate_slug_409(client: TestClient, auth_header) -> None:
    _create_org(client, auth_header, slug="acme")
    response = client.post(
        "/api/v1/organizations",
        json={"name": "Acme Two", "slug": "acme"},
        headers=auth_header("owner-1"),
    )
    assert response.status_code == 409


def test_create_organization_unique_slug_auto(client: TestClient, auth_header) -> None:
    one = _create_org(client, auth_header, slug=None, name="Acme Inc")
    two = _create_org(client, auth_header, slug=None, name="Acme Inc")
    assert one["slug"] != two["slug"]


def test_list_my_organizations(client: TestClient, auth_header) -> None:
    _create_org(client, auth_header, slug="acme")
    _create_org(client, auth_header, slug="globex")
    response = client.get("/api/v1/organizations", headers=auth_header("owner-1"))
    assert response.status_code == 200
    assert {org["slug"] for org in response.json()} == {"acme", "globex"}


def test_list_organizations_scoped_to_user(client: TestClient, auth_header) -> None:
    _create_org(client, auth_header, sub="alice", slug="aliceco")
    response = client.get("/api/v1/organizations", headers=auth_header("bob"))
    assert response.status_code == 200
    assert response.json() == []


def test_get_organization_as_non_member_404(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    _provision_user(db, "bob", "bob@example.com")

    response = client.get(
        f"/api/v1/organizations/{org['id']}", headers=auth_header("bob")
    )
    assert response.status_code == 404


def test_get_organization_as_member_200(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="MEMBER"
        )
    )
    db.commit()

    response = client.get(
        f"/api/v1/organizations/{org['id']}", headers=auth_header("bob")
    )
    assert response.status_code == 200
    assert response.json()["id"] == org["id"]


def test_update_organization_requires_admin(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="MEMBER"
        )
    )
    db.commit()

    member_update = client.patch(
        f"/api/v1/organizations/{org['id']}",
        json={"name": "New Name"},
        headers=auth_header("bob"),
    )
    assert member_update.status_code == 403

    owner_update = client.patch(
        f"/api/v1/organizations/{org['id']}",
        json={"name": "New Name"},
        headers=auth_header("alice"),
    )
    assert owner_update.status_code == 200
    assert owner_update.json()["name"] == "New Name"


def test_add_member_requires_admin(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="VIEWER"
        )
    )
    db.commit()

    carol = _provision_user(db, "carol", "carol@example.com")
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": carol.email, "role": "MEMBER"},
        headers=auth_header("bob"),
    )
    assert response.status_code == 403


def test_add_member_flow(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")

    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": bob.email, "role": "MANAGER"},
        headers=auth_header("alice"),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "bob@example.com"
    assert body["role"] == "MANAGER"


def test_add_member_unknown_email_404(client: TestClient, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": "nobody@example.com", "role": "MEMBER"},
        headers=auth_header("alice"),
    )
    assert response.status_code == 404


def test_add_member_duplicate_409(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="MEMBER"
        )
    )
    db.commit()
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": bob.email, "role": "MEMBER"},
        headers=auth_header("alice"),
    )
    assert response.status_code == 409


def test_remove_member_owner_forbidden(client: TestClient, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    owner = client.get("/api/v1/me", headers=auth_header("alice")).json()
    response = client.delete(
        f"/api/v1/organizations/{org['id']}/members/{owner['id']}",
        headers=auth_header("alice"),
    )
    assert response.status_code == 400


def test_remove_member_scoped(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="MEMBER"
        )
    )
    db.commit()

    response = client.delete(
        f"/api/v1/organizations/{org['id']}/members/{bob.id}",
        headers=auth_header("alice"),
    )
    assert response.status_code == 204
    assert (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == org["id"],
            OrganizationMember.user_id == bob.id,
        )
        .one_or_none()
        is None
    )


def test_update_member_role_requires_admin(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="MEMBER"
        )
    )
    db.commit()

    denied = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{bob.id}",
        json={"role": "ADMIN"},
        headers=auth_header("bob"),
    )
    assert denied.status_code == 403

    granted = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{bob.id}",
        json={"role": "ADMIN"},
        headers=auth_header("alice"),
    )
    assert granted.status_code == 200
    assert granted.json()["role"] == "ADMIN"


def test_add_member_cannot_grant_owner(
    client: TestClient, db: Session, auth_header
) -> None:
    """An ADMIN must never be able to mint a co-owner via the add-member API."""
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(organization_id=org["id"], user_id=bob.id, role="ADMIN")
    )
    db.commit()
    carol = _provision_user(db, "carol", "carol@example.com")

    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": carol.email, "role": "OWNER"},
        headers=auth_header("bob"),
    )
    assert response.status_code == 400
    assert (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == org["id"],
            OrganizationMember.user_id == carol.id,
        )
        .one_or_none()
        is None
    )


def test_update_member_role_cannot_demote_owner(
    client: TestClient, db: Session, auth_header
) -> None:
    """An ADMIN must never be able to strip the OWNER of their role."""
    org = _create_org(client, auth_header, sub="alice")
    owner = client.get("/api/v1/me", headers=auth_header("alice")).json()
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(organization_id=org["id"], user_id=bob.id, role="ADMIN")
    )
    db.commit()

    response = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{owner['id']}",
        json={"role": "VIEWER"},
        headers=auth_header("bob"),
    )
    assert response.status_code == 400
    ownership = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == org["id"],
            OrganizationMember.user_id == owner["id"],
        )
        .one()
    )
    assert ownership.role == "OWNER"


def test_update_member_role_cannot_grant_owner(
    client: TestClient, db: Session, auth_header
) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    db.add(
        OrganizationMember(organization_id=org["id"], user_id=bob.id, role="ADMIN")
    )
    db.commit()

    response = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{bob.id}",
        json={"role": "OWNER"},
        headers=auth_header("alice"),
    )
    assert response.status_code == 400


def test_members_list_only_contains_members(client: TestClient, db: Session, auth_header) -> None:
    org = _create_org(client, auth_header, sub="alice")
    bob = _provision_user(db, "bob", "bob@example.com")
    carol = _provision_user(db, "carol", "carol@example.com")
    db.add(
        OrganizationMember(
            organization_id=org["id"], user_id=bob.id, role="MEMBER"
        )
    )
    db.commit()

    response = client.get(
        f"/api/v1/organizations/{org['id']}/members", headers=auth_header("alice")
    )
    body = response.json()
    assert response.status_code == 200
    assert {m["email"] for m in body} == {"alice@example.com", "bob@example.com"}
    assert carol.email not in {m["email"] for m in body}
