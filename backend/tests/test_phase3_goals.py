"""Goal endpoint tests (Phase 3): RBAC, tenant scoping, employee binding."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.goal import Goal
from tests.phase3_helpers import (
    add_member,
    create_employee,
    create_org,
    provision_user,
)


def _goal_pair(
    client: TestClient, auth_header, *, sub: str = "owner", slug: str = "goalco"
) -> tuple[int, int]:
    org = create_org(client, auth_header, sub=sub, slug=f"{slug}-{sub}", name="Goal Co")
    employee = create_employee(client, auth_header, organization_id=org["id"], sub=sub)
    return org["id"], employee["id"]


def _create_goal(
    client: TestClient, auth_header, organization_id: int, *, sub: str = "owner", **overrides
) -> dict:
    payload = {
        "title": "Grow traffic",
        "objective_type": "TRAFFIC",
        "target_value": 10000,
        "priority": "HIGH",
        "status": "ACTIVE",
        **overrides,
    }
    response = client.post(
        f"/api/v1/organizations/{organization_id}/goals",
        json=payload,
        headers=auth_header(sub),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_create_goal_201(client: TestClient, auth_header) -> None:
    org, _ = _goal_pair(client, auth_header)
    goal = _create_goal(client, auth_header, org)
    assert goal["title"] == "Grow traffic"
    assert goal["organization_id"] == org


def test_goal_can_bind_same_org_employee(client: TestClient, auth_header) -> None:
    org, employee_id = _goal_pair(client, auth_header)
    goal = _create_goal(client, auth_header, org, employee_id=employee_id)
    assert goal["employee_id"] == employee_id


def test_goal_cross_org_employee_404(client: TestClient, db: Session, auth_header) -> None:
    org_a, emp_a = _goal_pair(client, auth_header, sub="alice")
    org_b, _ = _goal_pair(client, auth_header, sub="bob")

    response = client.post(
        f"/api/v1/organizations/{org_b}/goals",
        json={"title": "Hijack", "objective_type": "TRAFFIC", "employee_id": emp_a},
        headers=auth_header("alice"),
    )
    assert response.status_code == 404


def test_goal_org_level_no_employee(client: TestClient, auth_header) -> None:
    org, _ = _goal_pair(client, auth_header)
    goal = _create_goal(client, auth_header, org)
    assert goal["employee_id"] is None


def test_goal_validation_400(client: TestClient, auth_header) -> None:
    org, _ = _goal_pair(client, auth_header)
    response = client.post(
        f"/api/v1/organizations/{org}/goals",
        json={"title": "Bad", "objective_type": "TRAFFIC", "priority": "MAXIMUM"},
        headers=auth_header("owner"),
    )
    assert response.status_code == 400


def test_goal_negative_target_422(client: TestClient, auth_header) -> None:
    org, _ = _goal_pair(client, auth_header)
    response = client.post(
        f"/api/v1/organizations/{org}/goals",
        json={"title": "Bad", "objective_type": "TRAFFIC", "target_value": -5},
        headers=auth_header("owner"),
    )
    assert response.status_code == 422


def test_goal_update_and_get(client: TestClient, auth_header) -> None:
    org, _ = _goal_pair(client, auth_header)
    goal = _create_goal(client, auth_header, org)

    updated = client.patch(
        f"/api/v1/organizations/{org}/goals/{goal['id']}",
        json={"status": "COMPLETED", "current_value": 10000},
        headers=auth_header("owner"),
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "COMPLETED"

    fetched = client.get(
        f"/api/v1/organizations/{org}/goals/{goal['id']}",
        headers=auth_header("owner"),
    )
    assert fetched.status_code == 200
    assert fetched.json()["current_value"] == "10000.00"


def test_goal_delete(client: TestClient, db: Session, auth_header) -> None:
    org, _ = _goal_pair(client, auth_header)
    goal = _create_goal(client, auth_header, org)

    response = client.delete(
        f"/api/v1/organizations/{org}/goals/{goal['id']}",
        headers=auth_header("owner"),
    )
    assert response.status_code == 204
    assert (
        db.query(Goal).filter(Goal.id == goal["id"]).one_or_none() is None
    )


def test_goal_cross_org_not_visible(client: TestClient, db: Session, auth_header) -> None:
    org_a, _ = _goal_pair(client, auth_header, sub="alice")
    goal_a = _create_goal(client, auth_header, org_a, sub="alice")
    org_b, _ = _goal_pair(client, auth_header, sub="bob")

    response = client.get(
        f"/api/v1/organizations/{org_b}/goals/{goal_a['id']}",
        headers=auth_header("alice"),
    )
    assert response.status_code == 404


def test_viewer_can_read_not_write(client: TestClient, db: Session, auth_header) -> None:
    org, _ = _goal_pair(client, auth_header)
    _create_goal(client, auth_header, org)
    viewer = provision_user(db, "viewer", "viewer@example.com")
    add_member(db, organization_id=org, user=viewer, role="VIEWER")

    read = client.get(f"/api/v1/organizations/{org}/goals", headers=auth_header("viewer"))
    assert read.status_code == 200

    write = client.post(
        f"/api/v1/organizations/{org}/goals",
        json={"title": "Nope", "objective_type": "TRAFFIC"},
        headers=auth_header("viewer"),
    )
    assert write.status_code == 403


def test_goal_list_scoped_to_org(client: TestClient, auth_header) -> None:
    org_a, _ = _goal_pair(client, auth_header, sub="alice")
    _create_goal(client, auth_header, org_a, sub="alice", title="A goal")
    org_b, _ = _goal_pair(client, auth_header, sub="bob")
    _create_goal(client, auth_header, org_b, sub="bob", title="B goal")

    listed = client.get(
        f"/api/v1/organizations/{org_a}/goals", headers=auth_header("alice")
    )
    assert listed.status_code == 200
    assert {g["title"] for g in listed.json()} == {"A goal"}
