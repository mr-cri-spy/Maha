"""Shared Phase 5 helpers: tenant seeding + task-plane builders.

Follows the `phase3_helpers` pattern: minimal scaffolding (org + roles + AI
employee + goal) plus deterministic builders for the task-engine tables, so
API and engine tests share one vocabulary. Phase 5 jobs run inline (eager
Celery) in tests; a helper gateway lets the fake provider return valid plan
JSON so the planner path can be exercised end-to-end without a network.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.tasks import Plan, Task, TaskRun, TaskStep
from app.modules.ai.gateway import AIGateway
from app.modules.ai.providers.base import ProviderAdapter, ProviderResult, ProviderUsage
from app.modules.tasks.repositories import PlansRepository
from tests.phase3_helpers import add_member, create_employee, create_org, provision_user

OWNER = "ph5owner"
MANAGER = "ph5mgr"
VIEWER = "ph5view"
OTHER = "ph5other"


def provision_phase5(
    client: TestClient,
    auth_header: Any,
    db: Session,
    *,
    org_slug: str = "phase5-org",
    other_slug: str = "phase5-other",
) -> dict[str, Any]:
    """Seed users, an org (owner/manager/viewer), a foreign org, and a primary
    ACTIVE AI employee with a fake-provider configuration."""
    provision_user(db, OWNER, f"{OWNER}@example.com")
    org = create_org(client, auth_header, sub=OWNER, slug=org_slug, name="Phase5 Org")
    for sub, role in ((MANAGER, "MANAGER"), (VIEWER, "VIEWER")):
        user = provision_user(db, sub, f"{sub}@example.com")
        add_member(db, organization_id=org["id"], user=user, role=role)
    provision_user(db, OTHER, f"{OTHER}@example.com")
    other_org = create_org(client, auth_header, sub=OTHER, slug=other_slug, name="Other Org")
    emp = create_employee(client, auth_header, organization_id=org["id"], sub=OWNER)
    from tests.phase3_helpers import employee_row

    row = employee_row(db, organization_id=org["id"])
    row.configuration = {
        "provider": "fake",
        "model": "fake-generator",
        "max_retries": 1,
    }
    db.commit()
    return {"org": org, "emp": emp, "other_org": other_org, "owner_id": org["id"]}


def create_goal(
    client: TestClient,
    auth_header: Any,
    *,
    organization_id: int,
    sub: str = OWNER,
    **overrides: Any,
) -> dict[str, Any]:
    payload = {
        "title": "Grow pipeline",
        "description": "Increase qualified leads",
        "objective_type": "REVENUE",
        "priority": "HIGH",
        **overrides,
    }
    resp = client.post(
        f"/api/v1/organizations/{organization_id}/goals",
        json=payload,
        headers=auth_header(sub),
    )
    assert resp.status_code == 201, resp.text
    return dict(resp.json())


# --- structured plan builders -----------------------------------------------
def make_step(
    position: int, action_type: str, input_: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {"position": position, "action_type": action_type, "input": input_ or {}}


def make_task(
    position: int,
    *steps: dict[str, Any],
    title: str = "Task",
    task_type: str = "GENERATION",
    priority: str = "MEDIUM",
    depends_on: list[int] | None = None,
) -> dict[str, Any]:
    return {
        "position": position,
        "title": title,
        "description": None,
        "task_type": task_type,
        "priority": priority,
        "depends_on": depends_on or [],
        "steps": list(steps),
    }


def make_plan_json(
    *tasks: dict[str, Any],
    title: str = "Plan",
    summary: str = "Summary",
) -> dict[str, Any]:
    return {"title": title, "summary": summary, "tasks": list(tasks)}


# --- gateway that returns valid plan JSON -----------------------------------
class PlanJsonAdapter(ProviderAdapter):
    """Fake adapter that returns `payload` for planner prompts and a plain text
    result for ordinary ai_generate step prompts."""

    provider_name = "fake"

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.call_count = 0

    def generate(
        self,
        *,
        model: str,
        system: str,
        messages: list[Any],
        temperature: float,
        max_tokens: int,
        timeout_seconds: int,
    ) -> ProviderResult:
        self.call_count += 1
        prompt = "\n".join(m.content for m in messages)
        text = (
            json.dumps(self.payload) if "[Output spec]" in prompt else "step result text"
        )
        return ProviderResult(
            text=text,
            usage=ProviderUsage(input_tokens=12, output_tokens=8, total_tokens=20, latency_ms=3),
            provider="fake",
            model="fake-generator",
        )


def plan_gateway(payload: dict[str, Any]) -> AIGateway:
    """Return a gateway whose fake adapter returns `payload` for planner calls."""
    return AIGateway(adapters={"fake": PlanJsonAdapter(payload)})


class FlakyStepAdapter(ProviderAdapter):
    """Fails the first `fail_times` ai_generate step calls, then succeeds; the
    planner prompt always succeeds (returns `payload`)."""

    provider_name = "fake"

    def __init__(self, payload: dict[str, Any], fail_times: int = 1) -> None:
        self.payload = payload
        self.fail_times = fail_times
        self.step_calls = 0

    def generate(
        self,
        *,
        model: str,
        system: str,
        messages: list[Any],
        temperature: float,
        max_tokens: int,
        timeout_seconds: int,
    ) -> ProviderResult:
        prompt = "\n".join(m.content for m in messages)
        if "[Output spec]" in prompt:
            return plan_json_result(self.payload)
        self.step_calls += 1
        if self.step_calls <= self.fail_times:
            from app.modules.ai import errors

            raise errors.AIRateLimitError("fake rate limit")
        return plan_json_result(self.payload)


def plan_json_result(text_or_payload: Any) -> ProviderResult:
    import json as _json

    if isinstance(text_or_payload, dict):
        text = _json.dumps(text_or_payload)
    else:
        text = str(text_or_payload)
    return ProviderResult(
        text=text,
        usage=ProviderUsage(input_tokens=12, output_tokens=8, total_tokens=20, latency_ms=3),
        provider="fake",
        model="fake-generator",
    )


def flaky_step_gateway(payload: dict[str, Any], *, fail_times: int = 1) -> AIGateway:
    return AIGateway(adapters={"fake": FlakyStepAdapter(payload, fail_times=fail_times)})


def patch_gateways(monkeypatch: Any, gateway: AIGateway) -> None:
    """Route planner AND step execution through a deterministic fake gateway."""
    import app.modules.tasks.plans_service as plans_service
    import app.modules.tasks.task_engine as task_engine

    monkeypatch.setattr(plans_service, "build_gateway", lambda: gateway)
    monkeypatch.setattr(task_engine, "build_gateway", lambda: gateway)


# --- direct task-plane builders (engine tests) ------------------------------
def seed_task(
    db: Session,
    *,
    organization_id: int,
    employee_id: int,
    goal_id: int | None = None,
    plan_id: int | None = None,
    status: str = "PLANNED",
    steps: list[dict[str, Any]] | None = None,
    task_type: str = "GENERATION",
    title: str = "Engine task",
) -> Task:
    task = Task(
        organization_id=organization_id,
        created_by_user_id=None,
        goal_id=goal_id,
        plan_id=plan_id,
        employee_id=employee_id,
        title=title,
        task_type=task_type,
        status=status,
        position=1,
        depends_on=[],
    )
    db.add(task)
    db.flush()
    for step in steps or []:
        db.add(
            TaskStep(
                organization_id=organization_id,
                task_id=task.id,
                position=step["position"],
                action_type=step["action_type"],
                input_json=step.get("input") or {},
                status=step.get("status", "PENDING"),
            )
        )
    db.commit()
    db.refresh(task)
    return task


def seed_run(
    db: Session,
    *,
    organization_id: int,
    task_id: int,
    run_number: int = 1,
    status: str = "QUEUED",
    trigger: str = "MANUAL",
) -> TaskRun:
    run = TaskRun(
        organization_id=organization_id,
        task_id=task_id,
        run_number=run_number,
        status=status,
        trigger=trigger,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def seed_plan_shell(
    db: Session,
    *,
    organization_id: int,
    goal_id: int | None,
    employee_id: int | None,
    title: str = "Plan",
) -> Plan:
    return PlansRepository(db, organization_id).create_shell(
        goal_id=goal_id, employee_id=employee_id, created_by_user_id=None, title=title
    )
