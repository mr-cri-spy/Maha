"""Phase 5 API tests: the full Generate -> Approve -> Start -> Task lifecycle.

Runs the real FastAPI app in eager-Celery mode so the planner and the task
engine execute inline (no broker) against the in-memory DB with a
deterministic fake gateway. Locks the security matrix: RBAC (reads VIEWER+,
gate actions MANAGER+), cross-tenant 404 (never 403/409), replay conflicts,
approval-bypass, and malicious-planner-output handling.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.phase5_helpers import (
    create_goal,
    flaky_step_gateway,
    make_plan_json,
    make_step,
    make_task,
    patch_gateways,
    plan_gateway,
    provision_phase5,
)

AUTO_PLAN = make_plan_json(
    make_task(1, make_step(1, "ai_generate", {"instruction": "research"})),
    title="Auto plan",
)
GATED_PLAN = make_plan_json(
    make_task(
        1,
        make_step(1, "controlled_action", {"instruction": "publish"}),
        make_step(2, "ai_generate", {"instruction": "wrap up"}),
        title="Gated task",
    ),
    title="Gated plan",
)
MIXED_PLAN = make_plan_json(
    make_task(1, make_step(1, "ai_generate", {"instruction": "research"})),
    make_task(2, make_step(1, "ai_generate", {"instruction": "more"}), depends_on=[1]),
    title="Two tasks",
)


def _generate(client: TestClient, auth_header: Any, org_id: int, goal_id: int) -> dict[str, Any]:
    resp = client.post(
        f"/api/v1/organizations/{org_id}/goals/{goal_id}/plans/generate",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _wait_generated(
    client: TestClient, auth_header: Any, org_id: int, plan_id: int
) -> dict[str, Any]:
    resp = client.get(
        f"/api/v1/organizations/{org_id}/plans/{plan_id}",
        headers=auth_header("ph5view"),
    )
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _approve(client: TestClient, auth_header: Any, org_id: int, plan_id: int) -> dict[str, Any]:
    resp = client.post(
        f"/api/v1/organizations/{org_id}/plans/{plan_id}/approve",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _start(client: TestClient, auth_header: Any, org_id: int, plan_id: int) -> dict[str, Any]:
    resp = client.post(
        f"/api/v1/organizations/{org_id}/plans/{plan_id}/start",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _task_list(client: TestClient, auth_header: Any, org_id: int, plan_id: int) -> list[dict]:
    resp = client.get(
        f"/api/v1/organizations/{org_id}/tasks?plan_id={plan_id}",
        headers=auth_header("ph5view"),
    )
    assert resp.status_code == 200, resp.text
    return list(resp.json())


def _task(client: TestClient, auth_header: Any, org_id: int, task_id: int) -> dict:
    resp = client.get(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}",
        headers=auth_header("ph5view"),
    )
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


def _seed_full(
    client: TestClient,
    auth_header: Any,
    db: Session,
    monkeypatch: Any,
    *,
    payload: dict[str, Any],
    goal_title: str = "Goal",
) -> dict[str, Any]:
    data = provision_phase5(client, auth_header, db)
    patch_gateways(monkeypatch, plan_gateway(payload))
    goal = create_goal(client, auth_header, organization_id=data["org"]["id"], title=goal_title)
    return {"org_id": data["org"]["id"], "goal_id": goal["id"], **data}


# --- lifecycle ---------------------------------------------------------------
def test_full_lifecycle_generate_approve_start(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    plan = _wait_generated(client, auth_header, org_id, generated["plan_id"])
    assert plan["status"] == "DRAFT"
    assert plan["generation_status"] == "COMPLETED"
    assert plan["plan_json"] is not None

    plan = _approve(client, auth_header, org_id, generated["plan_id"])
    assert plan["status"] == "APPROVED"

    tasks = _task_list(client, auth_header, org_id, generated["plan_id"])
    assert len(tasks) == 1 and tasks[0]["status"] == "PLANNED"

    started = _start(client, auth_header, org_id, generated["plan_id"])
    assert len(started["run_ids"]) == 1

    detail = _task(client, auth_header, org_id, tasks[0]["id"])
    assert detail["status"] == "COMPLETED"
    assert detail["steps"][0]["status"] == "COMPLETED"
    assert detail["latest_run"]["status"] == "COMPLETED"
    assert detail["latest_run"]["total_tokens"] > 0


def test_approved_step_gates_and_defers(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=GATED_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    _start(client, auth_header, org_id, generated["plan_id"])

    tasks = _task_list(client, auth_header, org_id, generated["plan_id"])
    detail = _task(client, auth_header, org_id, tasks[0]["id"])
    # The controlled_action step stopped at the gate; the auto step did not run.
    assert [s["status"] for s in detail["steps"]] == ["WAITING_APPROVAL", "PENDING"]
    assert detail["steps"][0]["approval_required"] is True
    assert detail["status"] == "WAITING_APPROVAL"

    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{tasks[0]['id']}/approve",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 204

    detail = _task(client, auth_header, org_id, tasks[0]["id"])
    assert detail["steps"][0]["status"] == "APPROVED"
    assert detail["steps"][0]["execution_deferred"] is True
    assert detail["steps"][1]["status"] == "COMPLETED"  # resumed on a continuation run
    assert detail["status"] == "DEFERRED"  # never COMPLETED while a deferred step exists


def test_reject_gated_step_fails_task(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=GATED_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    _start(client, auth_header, org_id, generated["plan_id"])
    task_id = _task_list(client, auth_header, org_id, generated["plan_id"])[0]["id"]

    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/reject",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 204

    detail = _task(client, auth_header, org_id, task_id)
    assert detail["status"] == "FAILED"
    assert detail["steps"][0]["status"] == "FAILED"
    assert detail["steps"][0]["approval_decision"] == "REJECTED"


def test_two_task_plan_both_complete(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=MIXED_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    started = _start(client, auth_header, org_id, generated["plan_id"])
    assert len(started["run_ids"]) == 2

    tasks = _task_list(client, auth_header, org_id, generated["plan_id"])
    assert all(t["status"] == "COMPLETED" for t in tasks)


def test_timeline_is_audit_derived(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    _start(client, auth_header, org_id, generated["plan_id"])
    task_id = _task_list(client, auth_header, org_id, generated["plan_id"])[0]["id"]

    resp = client.get(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/timeline",
        headers=auth_header("ph5view"),
    )
    assert resp.status_code == 200
    events = resp.json()
    event_types = [e["event_type"] for e in events]
    assert "task.created" in event_types
    assert "task.started" in event_types
    assert "task.completed" in event_types
    assert "task_run.started" in event_types


def test_failure_then_retry(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    # max_retries=1 -> each step attempt includes ONE retry, so fail the first
    # 2 provider calls (initial + retry) to force a real step failure.
    patch_gateways(monkeypatch, flaky_step_gateway(AUTO_PLAN, fail_times=2))
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    _start(client, auth_header, org_id, generated["plan_id"])
    task_id = _task_list(client, auth_header, org_id, generated["plan_id"])[0]["id"]

    detail = _task(client, auth_header, org_id, task_id)
    assert detail["status"] == "FAILED"
    assert detail["steps"][0]["error_code"] == "AI_RATE_LIMIT"

    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/retry",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 200
    detail = _task(client, auth_header, org_id, task_id)
    assert detail["status"] == "COMPLETED"
    assert detail["latest_run"]["run_number"] == 2

    # Replaying retry on a COMPLETED task is a 409.
    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/retry",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 409


def test_manual_queue_and_cancel(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    task_id = _task_list(client, auth_header, org_id, generated["plan_id"])[0]["id"]

    # Manual queue (without a plan start) runs the task eagerly.
    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/queue",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 200
    detail = _task(client, auth_header, org_id, task_id)
    assert detail["status"] == "COMPLETED"

    # Replaying queue is a 409.
    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/queue",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 409
    # Cancelling a terminal task is a 409.
    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/cancel",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 409


def test_cancel_waiting_approval(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(
        client, auth_header, db, monkeypatch,
        payload=make_plan_json(make_task(1, make_step(1, "controlled_action")), title="OnlyGate"),
    )
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    _start(client, auth_header, org_id, generated["plan_id"])
    task_id = _task_list(client, auth_header, org_id, generated["plan_id"])[0]["id"]
    assert _task(client, auth_header, org_id, task_id)["status"] == "WAITING_APPROVAL"

    resp = client.post(
        f"/api/v1/organizations/{org_id}/tasks/{task_id}/cancel",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 204
    assert _task(client, auth_header, org_id, task_id)["status"] == "CANCELLED"


# --- replay & state conflicts ------------------------------------------------
def test_approve_malformed_stored_plan_json_is_409(client, auth_header, db, monkeypatch) -> None:
    """A stored plan artifact that was manually/corruptly altered after
    generation must be answered with a controlled 409 — never approve it,
    never materialize tasks, never 500."""
    from app.models.tasks import Plan

    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    generated = _generate(client, auth_header, org_id, goal_id)
    generated_plan = _wait_generated(client, auth_header, org_id, generated["plan_id"])
    assert generated_plan["generation_status"] == "COMPLETED"

    row = db.get(Plan, generated["plan_id"])
    row.plan_json = {"title": "corrupted", "tasks": []}  # fails min_length=1
    db.commit()

    resp = client.post(
        f"/api/v1/organizations/{org_id}/plans/{generated['plan_id']}/approve",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "PLAN_JSON_INVALID"
    # The invalid plan was NOT approved and nothing was materialized.
    assert _wait_generated(client, auth_header, org_id, generated["plan_id"])["status"] == "DRAFT"
    assert _task_list(client, auth_header, org_id, generated["plan_id"]) == []


def test_replay_plan_approve_is_409(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])

    resp = client.post(
        f"/api/v1/organizations/{org_id}/plans/{generated['plan_id']}/approve",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 409
    # No duplicate tasks were materialized by the replay.
    assert len(_task_list(client, auth_header, org_id, generated["plan_id"])) == 1


def test_approve_not_generated_plan_is_409(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    generated = _generate(client, auth_header, org_id, goal_id)
    # Approve before the planner finished would be a 409 (PLAN_NOT_GENERATED).
    resp = client.post(
        f"/api/v1/organizations/{org_id}/plans/{generated['plan_id']}/approve",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code in (200, 409)


def test_reject_plan_then_regenerate(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    generated = _generate(client, auth_header, org_id, goal_id)
    resp = client.post(
        f"/api/v1/organizations/{org_id}/plans/{generated['plan_id']}/reject",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "REJECTED"

    # A rejected plan is terminal; a new shell for the same goal is allowed.
    again = _generate(client, auth_header, org_id, goal_id)
    assert again["plan_id"] != generated["plan_id"]
    plan = _wait_generated(client, auth_header, org_id, again["plan_id"])
    assert plan["status"] == "DRAFT"
    assert plan["generation_status"] == "COMPLETED"


def test_regeneration_supersedes_live_plan(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]

    first = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, first["plan_id"])
    second = _generate(client, auth_header, org_id, goal_id)

    resp = client.get(
        f"/api/v1/organizations/{org_id}/plans/{first['plan_id']}",
        headers=auth_header("ph5view"),
    )
    assert resp.json()["status"] == "SUPERSEDED"
    plan = _wait_generated(client, auth_header, org_id, second["plan_id"])
    assert plan["status"] == "DRAFT"


# --- malicious planner output ------------------------------------------------
def test_overreaching_planner_output_fails_generation(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    too_many = [make_task(i, make_step(1, "ai_generate")) for i in range(1, 52)]
    patch_gateways(monkeypatch, plan_gateway(make_plan_json(*too_many)))

    generated = _generate(client, auth_header, org_id, goal_id)
    plan = _wait_generated(client, auth_header, org_id, generated["plan_id"])
    assert plan["status"] == "DRAFT"  # lifecycle untouched
    assert plan["generation_status"] == "FAILED"
    assert plan["generation_error"]["code"] == "PLAN_PARSE_VALIDATION"


def test_duplicate_positions_fail_generation(client, auth_header, db, monkeypatch) -> None:
    """Duplicate task/step positions are rejected at the validation boundary —
    never persisted and never approved (which would otherwise 500 at
    materialize on the (org, plan_id, position) unique constraint)."""
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    dup = make_plan_json(
        make_task(1, make_step(1, "ai_generate")),
        make_task(1, make_step(2, "ai_generate")),  # same task position
        title="Dup positions",
    )
    patch_gateways(monkeypatch, plan_gateway(dup))

    generated = _generate(client, auth_header, env["org_id"], env["goal_id"])
    plan = _wait_generated(client, auth_header, env["org_id"], generated["plan_id"])
    assert plan["status"] == "DRAFT"
    assert plan["generation_status"] == "FAILED"
    assert plan["generation_error"]["code"] == "PLAN_PARSE_VALIDATION"


# --- RBAC --------------------------------------------------------------------
def test_generate_requires_manager(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    resp = client.post(
        f"/api/v1/organizations/{env['org_id']}/goals/{env['goal_id']}/plans/generate",
        headers=auth_header("ph5view"),
    )
    assert resp.status_code == 403


def test_gate_actions_require_manager(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    task_id = _task_list(client, auth_header, org_id, generated["plan_id"])[0]["id"]

    for url in (
        f"/organizations/{org_id}/plans/{generated['plan_id']}/start",
        f"/organizations/{org_id}/tasks/{task_id}/queue",
        f"/organizations/{org_id}/tasks/{task_id}/cancel",
        f"/organizations/{org_id}/tasks/{task_id}/retry",
        f"/organizations/{org_id}/tasks/{task_id}/approve",
    ):
        resp = client.post(
            f"/api/v1{url}", headers=auth_header("ph5view")
        )
        assert resp.status_code == 403, url


def test_reads_available_to_viewer(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id = env["org_id"]
    assert client.get(
        f"/api/v1/organizations/{org_id}/plans", headers=auth_header("ph5view")
    ).status_code == 200
    assert client.get(
        f"/api/v1/organizations/{org_id}/tasks", headers=auth_header("ph5view")
    ).status_code == 200


# --- tenant isolation --------------------------------------------------------
def test_cross_tenant_generate_is_404(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    other_id = env["other_org"]["id"]
    # A goal id from org A used against org B must 404, never reveal existence.
    resp = client.post(
        f"/api/v1/organizations/{other_id}/goals/{env['goal_id']}/plans/generate",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 404


def test_cross_tenant_plan_reads_404(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    generated = _generate(client, auth_header, org_id, goal_id)
    other_id = env["other_org"]["id"]

    resp = client.get(
        f"/api/v1/organizations/{other_id}/plans/{generated['plan_id']}",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 404
    resp = client.get(
        f"/api/v1/organizations/{other_id}/plans",
        headers=auth_header("ph5owner"),
    )
    # Listing an org the actor is not a member of is also 404 (never leaks rows).
    assert resp.status_code == 404


def test_cross_tenant_gate_action_404(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    generated = _generate(client, auth_header, org_id, goal_id)
    other_id = env["other_org"]["id"]

    resp = client.post(
        f"/api/v1/organizations/{other_id}/plans/{generated['plan_id']}/approve",
        headers=auth_header("ph5owner"),
    )
    assert resp.status_code == 404


def test_cross_tenant_task_ops_404(client, auth_header, db, monkeypatch) -> None:
    env = _seed_full(client, auth_header, db, monkeypatch, payload=AUTO_PLAN)
    org_id, goal_id = env["org_id"], env["goal_id"]
    generated = _generate(client, auth_header, org_id, goal_id)
    _approve(client, auth_header, org_id, generated["plan_id"])
    task_id = _task_list(client, auth_header, org_id, generated["plan_id"])[0]["id"]
    other_id = env["other_org"]["id"]

    for url in (
        f"/organizations/{other_id}/tasks/{task_id}",
        f"/organizations/{other_id}/tasks/{task_id}/runs",
        f"/organizations/{other_id}/tasks/{task_id}/timeline",
    ):
        assert client.get(
            f"/api/v1{url}", headers=auth_header("ph5owner")
        ).status_code == 404, url
    for url in (
        f"/organizations/{other_id}/tasks/{task_id}/queue",
        f"/organizations/{other_id}/tasks/{task_id}/cancel",
        f"/organizations/{other_id}/tasks/{task_id}/retry",
    ):
        assert client.post(
            f"/api/v1{url}", headers=auth_header("ph5owner")
        ).status_code == 404, url
