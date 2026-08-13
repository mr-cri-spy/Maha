"""Tenant-boundary tests: org isolation & role permissions (SEC-03).

Users must never observe or act on another organization's data, and the 404
(not 403) response to non-members prevents tenant enumeration (D-AUTH).
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.identity import OrganizationMember, User


def _provision_user(db: Session, sub: str, email: str) -> User:
    user = User(auth_subject=sub, email=email, full_name=sub)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _setup_two_orgs(client: TestClient, db: Session, auth_header) -> tuple[int, int]:
    org_a = client.post(
        "/api/v1/organizations",
        json={"name": "Org A", "slug": "org-a"},
        headers=auth_header("alice"),
    ).json()
    org_b = client.post(
        "/api/v1/organizations",
        json={"name": "Org B", "slug": "org-b"},
        headers=auth_header("bob"),
    ).json()
    return org_a["id"], org_b["id"]


def test_cross_org_read_is_404(client: TestClient, db: Session, auth_header) -> None:
    org_a, org_b = _setup_two_orgs(client, db, auth_header)
    response = client.get(
        f"/api/v1/organizations/{org_b}", headers=auth_header("alice")
    )
    assert response.status_code == 404
    # Alice's own org is still visible.
    assert (
        client.get(
            f"/api/v1/organizations/{org_a}", headers=auth_header("alice")
        ).status_code
        == 200
    )


def test_cross_org_members_list_is_404(
    client: TestClient, db: Session, auth_header
) -> None:
    org_a, org_b = _setup_two_orgs(client, db, auth_header)
    response = client.get(
        f"/api/v1/organizations/{org_b}/members", headers=auth_header("alice")
    )
    assert response.status_code == 404
    assert org_a  # silence unused-variable


def test_cross_org_write_is_404(client: TestClient, db: Session, auth_header) -> None:
    org_a, org_b = _setup_two_orgs(client, db, auth_header)
    carol = _provision_user(db, "carol", "carol@example.com")
    response = client.post(
        f"/api/v1/organizations/{org_b}/members",
        json={"email": carol.email, "role": "MEMBER"},
        headers=auth_header("alice"),
    )
    assert response.status_code == 404
    assert org_a


def test_cross_org_role_update_is_404(
    client: TestClient, db: Session, auth_header
) -> None:
    org_a, org_b = _setup_two_orgs(client, db, auth_header)
    response = client.patch(
        f"/api/v1/organizations/{org_b}",
        json={"name": "Hijacked"},
        headers=auth_header("alice"),
    )
    assert response.status_code == 404
    assert org_a


def test_viewer_cannot_modify_members(
    client: TestClient, db: Session, auth_header
) -> None:
    org_a, org_b = _setup_two_orgs(client, db, auth_header)
    viewer = _provision_user(db, "viewer", "viewer@example.com")
    db.add(
        OrganizationMember(
            organization_id=org_a, user_id=viewer.id, role="VIEWER"
        )
    )
    db.commit()

    response = client.post(
        f"/api/v1/organizations/{org_a}/members",
        json={"email": "nobody@example.com", "role": "MEMBER"},
        headers=auth_header("viewer"),
    )
    assert response.status_code == 403
    assert org_b


def test_member_cannot_update_organization(
    client: TestClient, db: Session, auth_header
) -> None:
    org_a, org_b = _setup_two_orgs(client, db, auth_header)
    member = _provision_user(db, "member", "member@example.com")
    db.add(
        OrganizationMember(
            organization_id=org_a, user_id=member.id, role="MEMBER"
        )
    )
    db.commit()

    response = client.patch(
        f"/api/v1/organizations/{org_a}",
        json={"name": "Not Allowed"},
        headers=auth_header("member"),
    )
    assert response.status_code == 403
    assert org_b


def test_nonexistent_org_id_is_404(client: TestClient, auth_header) -> None:
    response = client.get(
        "/api/v1/organizations/999999", headers=auth_header("alice")
    )
    assert response.status_code == 404
