"""AI employee + policy registry endpoint tests (Phase 3): RBAC and tenant scoping."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.employee import AIEmployee, EmployeePermission, EmployeeSkill, EmployeeTool
from app.models.identity import AuditLog
from tests.phase3_helpers import (
    add_member,
    create_employee,
    create_org,
    provision_user,
)


def _policy_pair(
    client: TestClient, auth_header, *, sub: str = "owner", slug: str = "empco"
) -> tuple[int, int]:
    """Return (organization_id, employee_id) for a fresh org + Maya."""
    org = create_org(client, auth_header, sub=sub, slug=f"{slug}-{sub}", name="Emp Co")
    employee = create_employee(client, auth_header, organization_id=org["id"], sub=sub)
    return org["id"], employee["id"]


# --- Employees ---------------------------------------------------------------
def test_create_employee_201(client: TestClient, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    body = client.get(
        f"/api/v1/organizations/{org}/employees/{employee_id}",
        headers=auth_header("owner"),
    ).json()
    assert body["name"] == "Maya"
    assert body["is_primary"] is True
    assert body["autonomy_level"] == 2
    assert body["status"] == "ACTIVE"


def test_list_employees(client: TestClient, auth_header) -> None:
    org, _ = _policy_pair(client, auth_header)
    create_employee(client, auth_header, organization_id=org, name="Byte")
    response = client.get(
        f"/api/v1/organizations/{org}/employees", headers=auth_header("owner")
    )
    assert response.status_code == 200
    assert {e["name"] for e in response.json()} == {"Maya", "Byte"}


def test_primary_employee_switches_exclusive(client: TestClient, auth_header) -> None:
    org, _ = _policy_pair(client, auth_header)
    second = create_employee(
        client, auth_header, organization_id=org, name="Byte", is_primary=True
    )

    first = client.get(
        f"/api/v1/organizations/{org}/employees", headers=auth_header("owner")
    ).json()
    primary = [e for e in first if e["is_primary"]]
    assert len(primary) == 1
    assert primary[0]["id"] == second["id"]


def test_employee_status_patch(client: TestClient, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    response = client.patch(
        f"/api/v1/organizations/{org}/employees/{employee_id}",
        json={"status": "PAUSED"},
        headers=auth_header("owner"),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "PAUSED"


def test_employee_status_patch_invalid_400(client: TestClient, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    response = client.patch(
        f"/api/v1/organizations/{org}/employees/{employee_id}",
        json={"status": "RANDOM"},
        headers=auth_header("owner"),
    )
    assert response.status_code == 400


def test_viewer_cannot_write_employee(client: TestClient, db: Session, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug="empco", name="Emp Co")
    viewer = provision_user(db, "viewer", "viewer@example.com")
    add_member(db, organization_id=org["id"], user=viewer, role="VIEWER")

    response = client.post(
        f"/api/v1/organizations/{org['id']}/employees",
        json={"name": "Nope"},
        headers=auth_header("viewer"),
    )
    assert response.status_code == 403


def test_cross_org_employee_not_visible(client: TestClient, db: Session, auth_header) -> None:
    org_a, emp_a = _policy_pair(client, auth_header, sub="alice")
    org_b, _ = _policy_pair(client, auth_header, sub="bob")

    response = client.get(
        f"/api/v1/organizations/{org_b}/employees/{emp_a}",
        headers=auth_header("alice"),
    )
    assert response.status_code == 404


# --- Skills ------------------------------------------------------------------
def test_skill_crud(client: TestClient, db: Session, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    payload = {"skill_key": "seo", "skill_name": "SEO", "enabled": True}
    created = client.post(
        f"/api/v1/organizations/{org}/employees/{employee_id}/skills",
        json=payload,
        headers=auth_header("owner"),
    )
    assert created.status_code == 201, created.text

    listing = client.get(
        f"/api/v1/organizations/{org}/employees/{employee_id}/skills",
        headers=auth_header("owner"),
    )
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    skill_id = created.json()["id"]
    deleted = client.delete(
        f"/api/v1/organizations/{org}/employees/{employee_id}/skills/{skill_id}",
        headers=auth_header("owner"),
    )
    assert deleted.status_code == 204
    assert (
        db.query(EmployeeSkill)
        .filter(EmployeeSkill.id == skill_id)
        .one_or_none()
        is None
    )


def test_skill_cross_org_employee_404(client: TestClient, auth_header) -> None:
    org_a, emp_a = _policy_pair(client, auth_header, sub="alice")
    org_b, _ = _policy_pair(client, auth_header, sub="bob")

    response = client.post(
        f"/api/v1/organizations/{org_b}/employees/{emp_a}/skills",
        json={"skill_key": "seo"},
        headers=auth_header("alice"),
    )
    assert response.status_code == 404


# --- Tools -------------------------------------------------------------------
def test_tool_crud_with_risk(client: TestClient, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    created = client.post(
        f"/api/v1/organizations/{org}/employees/{employee_id}/tools",
        json={"tool_key": "hubspot", "risk_level": "HIGH"},
        headers=auth_header("owner"),
    )
    assert created.status_code == 201, created.text
    assert created.json()["risk_level"] == "HIGH"


def test_tool_invalid_risk_400(client: TestClient, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    response = client.post(
        f"/api/v1/organizations/{org}/employees/{employee_id}/tools",
        json={"tool_key": "badenough", "risk_level": "SOMETIMES"},
        headers=auth_header("owner"),
    )
    assert response.status_code == 400


def test_tool_duplicate_key_409(client: TestClient, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    payload = {"tool_key": "hubspot", "risk_level": "HIGH"}
    first = client.post(
        f"/api/v1/organizations/{org}/employees/{employee_id}/tools",
        json=payload,
        headers=auth_header("owner"),
    )
    assert first.status_code == 201
    second = client.post(
        f"/api/v1/organizations/{org}/employees/{employee_id}/tools",
        json=payload,
        headers=auth_header("owner"),
    )
    assert second.status_code == 409


# --- Permissions -------------------------------------------------------------
def test_permission_crud(client: TestClient, db: Session, auth_header) -> None:
    org, employee_id = _policy_pair(client, auth_header)
    created = client.post(
        f"/api/v1/organizations/{org}/employees/{employee_id}/permissions",
        json={"permission_key": "publish-email", "permission_type": "APPROVAL"},
        headers=auth_header("owner"),
    )
    assert created.status_code == 201, created.text
    assert created.json()["permission_type"] == "APPROVAL"

    perm_id = created.json()["id"]
    client.delete(
        f"/api/v1/organizations/{org}/employees/{employee_id}/permissions/{perm_id}",
        headers=auth_header("owner"),
    )

    remaining = (
        db.query(EmployeePermission)
        .filter(EmployeePermission.id == perm_id)
        .one_or_none()
    )
    assert remaining is None


def test_delete_employee_cascades_policy(db: Session, client: TestClient, auth_header) -> None:
    org = create_org(client, auth_header, sub="owner", slug="empco", name="Emp Co")
    employee = create_employee(client, auth_header, organization_id=org["id"])

    client.post(
        f"/api/v1/organizations/{org['id']}/employees/{employee['id']}/skills",
        json={"skill_key": "seo"},
        headers=auth_header("owner"),
    )
    client.post(
        f"/api/v1/organizations/{org['id']}/employees/{employee['id']}/tools",
        json={"tool_key": "hubspot", "risk_level": "HIGH"},
        headers=auth_header("owner"),
    )

    response = client.delete(
        f"/api/v1/organizations/{org['id']}/employees/{employee['id']}",
        headers=auth_header("owner"),
    )
    assert response.status_code == 204

    assert (
        db.query(EmployeeSkill)
        .filter(EmployeeSkill.organization_id == org["id"])
        .count()
        == 0
    )
    assert (
        db.query(EmployeeTool)
        .filter(EmployeeTool.organization_id == org["id"])
        .count()
        == 0
    )
    assert (
        db.query(AIEmployee)
        .filter(AIEmployee.organization_id == org["id"])
        .count()
        == 0
    )


def test_delete_employee_is_audited_as_deleted(
    db: Session, client: TestClient, auth_header
) -> None:
    """Deletion must be greppable as `ai_employee.deleted`, not `.updated`."""
    org = create_org(client, auth_header, sub="owner", slug="empco", name="Emp Co")
    employee = create_employee(client, auth_header, organization_id=org["id"])

    response = client.delete(
        f"/api/v1/organizations/{org['id']}/employees/{employee['id']}",
        headers=auth_header("owner"),
    )
    assert response.status_code == 204

    event = (
        db.query(AuditLog)
        .filter(
            AuditLog.organization_id == org["id"],
            AuditLog.resource_type == "ai_employee",
            AuditLog.resource_id == str(employee["id"]),
        )
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert event is not None
    assert event.event_type == "ai_employee.deleted"


def test_employee_create_requires_auth(client: TestClient) -> None:
    response = client.post(
        "/api/v1/organizations/1/employees", json={"name": "Maya"}
    )
    assert response.status_code == 401
