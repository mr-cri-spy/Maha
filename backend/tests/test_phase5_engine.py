"""Phase 5 engine tests: the worker execution walk, idempotency, recovery.

These exercise `TaskEngine.run` against an in-memory DB with a stubbed AI
runtime so step execution is deterministic (no provider, no config). They lock
the §13/§14/§15 invariants:
- one run row = one attempt; duplicate delivery re-attaches and no-ops;
- CAS claims (run + task) are the only writer-concurrency guard;
- `controlled_action` stops at the gate (WAITING_APPROVAL), never executes;
- a task with a deferred (approved) step is DEFERRED, never COMPLETED;
- failures cascade step -> run -> task and skip remaining PENDING steps;
- reconcile fails genuinely-stale RUNNING runs / GENERATING plans only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models.tasks import Task, TaskRun, TaskStep
from app.modules.ai import errors
from app.modules.ai.gateway import GatewayResult
from app.modules.ai.providers.base import ProviderUsage
from app.modules.tasks.reconcile import reconcile_stale_plans, reconcile_stale_runs
from app.modules.tasks.repositories import RunsRepository
from app.modules.tasks.task_engine import TaskEngine
from tests.phase3_helpers import employee_row
from tests.phase5_helpers import (
    make_step,
    provision_phase5,
    seed_run,
    seed_task,
)


class StubRuntime:
    """Deterministic AI runtime: returns a metered result or raises."""

    def __init__(self, *, text: str = "generated", fail: Exception | None = None) -> None:
        self.text = text
        self.fail = fail
        self.calls = 0

    def generate(
    self, *, organization_id: int, employee_id: int, user_request: str,
    user_id: int | None = None
    ) -> GatewayResult:
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        return GatewayResult(
            text=self.text,
            operation="generate",
            provider="fake",
            model="fake-generator",
            usage=ProviderUsage(
                input_tokens=10, output_tokens=5, total_tokens=15, latency_ms=7
            ),
            estimated_cost_usd=Decimal("0.002"),
            request_id=f"req-{self.calls}",
        )


def _run_engine(
    db: Session, *, task: Task, run: TaskRun, stub: StubRuntime, monkeypatch: Any
) -> None:
    monkeypatch.setattr(TaskEngine, "_ai_runtime", lambda self: stub)
    TaskEngine(db).run(
        organization_id=task.organization_id,
        task_id=task.id,
        run_id=run.id,
        run_number=run.run_number,
        requested_by_user_id=None,
    )


# --- seeding -----------------------------------------------------------------
@pytest.fixture()
def seeded(client, auth_header, db: Session) -> dict[str, Any]:
    data = provision_phase5(client, auth_header, db)
    return {
        "org_id": data["org"]["id"],
        "emp_id": data["emp"]["id"],
        "emp": employee_row(db, organization_id=data["org"]["id"]),
    }


# --- happy path --------------------------------------------------------------
def test_auto_step_completes_task(client, auth_header, db: Session, seeded, monkeypatch) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "ai_generate", {"instruction": "research"})],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    stub = StubRuntime(text="research done")
    _run_engine(db, task=task, run=run, stub=stub, monkeypatch=monkeypatch)

    db.expire_all()
    task = db.get(Task, task.id)
    run = db.get(TaskRun, run.id)
    step = db.query(TaskStep).filter(TaskStep.task_id == task.id).one()
    assert task.status == "COMPLETED"
    assert run.status == "COMPLETED"
    assert step.status == "COMPLETED"
    assert step.result_json["text"] == "research done"
    assert run.total_tokens == 15
    assert float(run.estimated_cost_usd) == pytest.approx(0.002)
    assert run.request_id == "req-1"


def test_controlled_action_stops_at_gate(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "controlled_action", {"instruction": "post"})],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    stub = StubRuntime()
    _run_engine(db, task=task, run=run, stub=stub, monkeypatch=monkeypatch)

    db.expire_all()
    task = db.get(Task, task.id)
    run = db.get(TaskRun, run.id)
    step = db.query(TaskStep).filter(TaskStep.task_id == task.id).one()
    assert stub.calls == 0  # NEVER executed (SEC-10)
    assert step.status == "WAITING_APPROVAL"
    assert step.approval_required is True
    assert task.status == "WAITING_APPROVAL"
    assert run.status == "COMPLETED"  # the attempt did all its usable work


def test_mixed_steps_gate_second(client, auth_header, db: Session, seeded, monkeypatch) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[
            make_step(1, "ai_generate", {"instruction": "research"}),
            make_step(2, "controlled_action", {"instruction": "publish"}),
        ],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    stub = StubRuntime()
    _run_engine(db, task=task, run=run, stub=stub, monkeypatch=monkeypatch)

    db.expire_all()
    steps = db.query(TaskStep).filter(TaskStep.task_id == task.id).order_by(TaskStep.position).all()
    assert [s.status for s in steps] == ["COMPLETED", "WAITING_APPROVAL"]
    task = db.get(Task, task.id)
    run = db.get(TaskRun, run.id)
    assert task.status == "WAITING_APPROVAL"
    assert run.status == "COMPLETED"
    assert run.total_tokens == 15  # only the auto step burned tokens


def test_approved_step_defers_never_completes(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    """D-PH5-GATE-APPROVED: approving the gated step defers the task; it is
    NEVER COMPLETED while a deferred step exists."""
    from app.modules.tasks.tasks_service import TasksService

    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "controlled_action")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    _run_engine(db, task=task, run=run, stub=StubRuntime(), monkeypatch=monkeypatch)

    # Human approves the gated step -> DEFERRED (Phase 9 resumes execution).
    TasksService(db, org_id).approve_step(task_id=task.id, acting_user_id=None)

    db.expire_all()
    step = db.query(TaskStep).filter(TaskStep.task_id == task.id).one()
    task = db.get(Task, task.id)
    assert step.status == "APPROVED"
    assert step.approval_decision == "APPROVED"
    assert step.execution_deferred is True
    assert task.status == "DEFERRED"  # never COMPLETED


def test_approved_step_resumes_remaining(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    """Approving the gated step resumes remaining auto steps (a continuation run)."""
    from app.modules.tasks.tasks_service import TasksService

    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[
            make_step(1, "controlled_action"),
            make_step(2, "ai_generate", {"instruction": "wrap up"}),
        ],
        title="ResumeMe",
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    _run_engine(db, task=task, run=run, stub=StubRuntime(), monkeypatch=monkeypatch)

    db.expire_all()
    assert db.get(Task, task.id).status == "WAITING_APPROVAL"

    stub = StubRuntime(text="wrapped")
    monkeypatch.setattr(TaskEngine, "_ai_runtime", lambda self: stub)
    TasksService(db, org_id).approve_step(task_id=task.id, acting_user_id=None)

    db.expire_all()
    task = db.get(Task, task.id)
    steps = db.query(TaskStep).filter(TaskStep.task_id == task.id).order_by(TaskStep.position).all()
    # Deferred step stays APPROVED/deferred; the auto step completed on run 2.
    assert [s.status for s in steps] == ["APPROVED", "COMPLETED"]
    assert task.status == "DEFERRED"  # a deferred step exists -> never COMPLETED
    runs = RunsRepository(db, org_id).list_for_task(task.id)
    assert [r.run_number for r in runs] == [1, 2]


def test_rejected_step_fails_task(client, auth_header, db: Session, seeded, monkeypatch) -> None:
    from app.modules.tasks.tasks_service import TasksService

    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "controlled_action")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    _run_engine(db, task=task, run=run, stub=StubRuntime(), monkeypatch=monkeypatch)

    TasksService(db, org_id).reject_step(task_id=task.id, acting_user_id=None)

    db.expire_all()
    step = db.query(TaskStep).filter(TaskStep.task_id == task.id).one()
    task = db.get(Task, task.id)
    assert step.status == "FAILED"
    assert step.approval_decision == "REJECTED"
    assert step.error_code == "APPROVAL_REJECTED"
    assert task.status == "FAILED"


# --- failure cascades --------------------------------------------------------
def test_provider_failure_cascades_and_skips(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[
            make_step(1, "ai_generate"),
            make_step(2, "ai_generate"),
            make_step(3, "ai_generate"),
        ],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    stub = StubRuntime(fail=errors.AIRateLimitError("nope"))
    _run_engine(db, task=task, run=run, stub=stub, monkeypatch=monkeypatch)

    db.expire_all()
    steps = db.query(TaskStep).filter(TaskStep.task_id == task.id).order_by(TaskStep.position).all()
    # First step failed, remaining PENDING were short-circuited to SKIPPED.
    assert [s.status for s in steps] == ["FAILED", "SKIPPED", "SKIPPED"]
    assert steps[0].error_code == "AI_RATE_LIMIT"
    task = db.get(Task, task.id)
    run = db.get(TaskRun, run.id)
    assert run.status == "FAILED"
    assert run.error_code == "AI_RATE_LIMIT"
    assert task.status == "FAILED"


def test_inactive_employee_is_definitive_denial(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    emp = seeded["emp"]
    emp.status = "DISABLED"
    db.commit()

    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "ai_generate")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    stub = StubRuntime()
    _run_engine(db, task=task, run=run, stub=stub, monkeypatch=monkeypatch)

    db.expire_all()
    step = db.query(TaskStep).filter(TaskStep.task_id == task.id).one()
    assert stub.calls == 0  # never reached a provider
    assert step.status == "FAILED"
    assert step.error_code == "EMPLOYEE_INACTIVE"
    assert db.get(Task, task.id).status == "FAILED"
    assert db.get(TaskRun, run.id).status == "FAILED"


# --- idempotency & concurrency -----------------------------------------------
def test_duplicate_delivery_no_duplicate_execution(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "ai_generate")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    stub = StubRuntime()
    _run_engine(db, task=task, run=run, stub=stub, monkeypatch=monkeypatch)
    # Celery redelivers the SAME run id after a crash/ack-loss.
    _run_engine(db, task=task, run=run, stub=stub, monkeypatch=monkeypatch)

    db.expire_all()
    assert stub.calls == 1  # one provider call total
    assert db.query(TaskRun).filter(TaskRun.task_id == task.id).count() == 1
    step = db.query(TaskStep).filter(TaskStep.task_id == task.id).one()
    assert step.status == "COMPLETED"


def test_claim_is_cas_single_writer(client, auth_header, db: Session, seeded) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(db, organization_id=org_id, employee_id=emp_id, status="QUEUED")
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    # A duplicate delivery with the same run_id loses the claim.
    first = RunsRepository(db, org_id).claim(task.id, run.id)
    second = RunsRepository(db, org_id).claim(task.id, run.id)
    assert first is True
    assert second is False
    db.expire_all()
    assert db.get(TaskRun, run.id).status == "RUNNING"


def test_cancelled_before_start_closes_run(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "ai_generate")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    task.status = "CANCELLED"
    db.commit()

    _run_engine(db, task=task, run=run, stub=StubRuntime(), monkeypatch=monkeypatch)
    db.expire_all()
    assert db.get(TaskRun, run.id).status == "CANCELLED"
    assert db.get(Task, task.id).status == "CANCELLED"


# --- reconcile ---------------------------------------------------------------
def test_reconcile_fails_stale_running_run(client, auth_header, db: Session, seeded) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="RUNNING",
        steps=[
            make_step(1, "ai_generate"),
            make_step(2, "ai_generate"),
        ],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1, status="RUNNING")
    run.claimed_at = datetime.now(UTC) - timedelta(seconds=3600)
    task_row = db.get(Task, task.id)
    task_row.status = "RUNNING"
    db.commit()

    assert reconcile_stale_runs(db) == 1
    db.expire_all()
    run = db.get(TaskRun, run.id)
    task = db.get(Task, task.id)
    assert run.status == "FAILED"
    assert run.error_code == "RUN_STALE"
    assert task.status == "FAILED"
    steps = db.query(TaskStep).filter(TaskStep.task_id == task.id).order_by(TaskStep.position).all()
    # The stale run is failed and its not-yet-reached PENDING steps are skipped.
    assert [s.status for s in steps] == ["SKIPPED", "SKIPPED"]


def test_reconcile_never_fells_healthy_run(client, auth_header, db: Session, seeded) -> None:
    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="RUNNING",
        steps=[make_step(1, "ai_generate")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1, status="RUNNING")
    run.claimed_at = datetime.now(UTC)  # fresh lease
    db.commit()

    assert reconcile_stale_runs(db) == 0
    db.expire_all()
    assert db.get(TaskRun, run.id).status == "RUNNING"


def test_reconcile_fails_stale_generating_plan(client, auth_header, db: Session, seeded) -> None:
    from app.models.tasks import Plan
    from tests.phase5_helpers import seed_plan_shell

    org_id = seeded["org_id"]
    emp_id = seeded["emp_id"]
    plan = seed_plan_shell(db, organization_id=org_id, goal_id=None, employee_id=emp_id)
    plan.generation_status = "GENERATING"
    plan.updated_at = datetime.now(UTC) - timedelta(hours=2)
    db.commit()

    assert reconcile_stale_plans(db) == 1
    db.expire_all()
    plan = db.get(Plan, plan.id)
    assert plan.generation_status == "FAILED"
    assert plan.generation_error["code"] == "PLAN_GENERATION_STALE"
    assert plan.status == "DRAFT"  # lifecycle untouched


def test_reconcile_ignores_fresh_generating_plan(client, auth_header, db: Session, seeded) -> None:
    from app.models.tasks import Plan
    from tests.phase5_helpers import seed_plan_shell

    org_id = seeded["org_id"]
    emp_id = seeded["emp_id"]
    plan = seed_plan_shell(db, organization_id=org_id, goal_id=None, employee_id=emp_id)
    plan.generation_status = "GENERATING"
    db.commit()
    assert reconcile_stale_plans(db) == 0
    db.expire_all()
    assert db.get(Plan, plan.id).generation_status == "GENERATING"


# --- retry / cancel races ----------------------------------------------------
def test_retry_after_reconcile_resets_crashed_running_step(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    """A step left RUNNING by a crashed worker must be reset by retry, or the
    next walk silently skips it and the task completes with a step that is
    neither COMPLETED nor SKIPPED (completion-guard violation, §13/§15)."""
    from app.modules.tasks.tasks_service import TasksService

    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="RUNNING",
        steps=[
            make_step(1, "ai_generate", {"instruction": "one"}),
            make_step(2, "ai_generate", {"instruction": "two"}),
        ],
    )
    step1, step2 = (
        db.query(TaskStep)
        .filter(TaskStep.task_id == task.id)
        .order_by(TaskStep.position)
        .all()
    )
    step1.status = "RUNNING"  # in-flight when the worker crashed
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1, status="RUNNING")
    run.claimed_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()

    # Reconcile fails the stale run/task; only PENDING steps are skipped, so the
    # crashed in-flight step is left RUNNING.
    assert reconcile_stale_runs(db) == 1
    db.expire_all()
    assert db.get(Task, task.id).status == "FAILED"
    assert [
        s.status
        for s in db.query(TaskStep).filter(TaskStep.task_id == task.id).order_by(TaskStep.position)
    ] == ["RUNNING", "SKIPPED"]

    # The retry reset itself must return the orphaned RUNNING step to PENDING
    # (Fix: without it the next walk skips the step and the completion guard
    # marks the task COMPLETED with a step that is neither COMPLETED nor SKIPPED).
    from app.modules.tasks.repositories import TasksRepository

    TasksRepository(db, org_id).reset_steps_for_retry(task.id)
    db.expire_all()
    assert [
        s.status
        for s in db.query(TaskStep).filter(TaskStep.task_id == task.id).order_by(TaskStep.position)
    ] == ["PENDING", "PENDING"]

    # Full end-to-end: retry (eager) re-runs both steps to completion.
    new_run_id = TasksService(db, org_id).retry(task_id=task.id, acting_user_id=None)
    db.expire_all()
    assert [
        s.status
        for s in db.query(TaskStep).filter(TaskStep.task_id == task.id).order_by(TaskStep.position)
    ] == ["COMPLETED", "COMPLETED"]
    assert db.get(Task, task.id).status == "COMPLETED"
    assert db.get(TaskRun, new_run_id).status == "COMPLETED"


def test_worker_failure_does_not_overwrite_concurrent_cancel(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    """A gate/provider failure landing after a user cancel must not clobber the
    cancel: the worker only fails the run/task it still owns (§14)."""
    from sqlalchemy import update

    from app.models.tasks import Task as TaskRow

    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "ai_generate")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)

    class CancelThenFail(StubRuntime):
        def generate(self, **kwargs: Any) -> Any:
            db.execute(
                update(TaskRow).where(TaskRow.id == task.id).values(status="CANCELLED")
            )
            db.commit()
            raise errors.AIRateLimitError("boom")

    _run_engine(db, task=task, run=run, stub=CancelThenFail(), monkeypatch=monkeypatch)
    db.expire_all()
    assert db.get(Task, task.id).status == "CANCELLED"
    assert db.get(TaskRun, run.id).status == "FAILED"


def test_approval_does_not_overwrite_concurrent_cancel(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    """An approval decision racing a user cancel must be a 409 with a fully
    rolled-back decision — never a task silently flipped out of CANCELLED."""
    from sqlalchemy import update

    from app.models.tasks import Task as TaskRow
    from app.modules.tasks.errors import TaskStateError
    from app.modules.tasks.tasks_service import TasksService

    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[
            make_step(1, "controlled_action"),
            make_step(2, "ai_generate", {"instruction": "wrap up"}),
        ],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    _run_engine(db, task=task, run=run, stub=StubRuntime(), monkeypatch=monkeypatch)
    db.expire_all()
    assert db.get(Task, task.id).status == "WAITING_APPROVAL"

    svc = TasksService(db, org_id)
    original_steps = svc._tasks.steps
    calls = {"n": 0}

    def racing_steps(task_id: int) -> Any:
        # The user's cancel commits during the approval's step lookup, i.e.
        # after the step-decision CAS but before the task lifecycle flip.
        calls["n"] += 1
        if calls["n"] == 1:
            db.execute(
                update(TaskRow).where(TaskRow.id == task_id).values(status="CANCELLED")
            )
            db.commit()
        return original_steps(task_id)

    svc._tasks.steps = racing_steps
    with pytest.raises(TaskStateError) as excinfo:
        svc.approve_step(task_id=task.id, acting_user_id=None)
    assert excinfo.value.http_status == 409

    db.expire_all()
    assert db.get(Task, task.id).status == "CANCELLED"
    step = (
        db.query(TaskStep)
        .filter(TaskStep.task_id == task.id, TaskStep.position == 1)
        .one()
    )
    assert step.status == "WAITING_APPROVAL"
    assert step.approval_decision is None
    assert step.execution_deferred is False


# --- approval double-decision is a conflict ----------------------------------
def test_second_approval_decision_is_conflict(
    client, auth_header, db: Session, seeded, monkeypatch
) -> None:
    from app.modules.tasks.errors import TaskStateError
    from app.modules.tasks.tasks_service import TasksService

    org_id, emp_id = seeded["org_id"], seeded["emp_id"]
    task = seed_task(
        db, organization_id=org_id, employee_id=emp_id, status="QUEUED",
        steps=[make_step(1, "controlled_action")],
    )
    run = seed_run(db, organization_id=org_id, task_id=task.id, run_number=1)
    _run_engine(db, task=task, run=run, stub=StubRuntime(), monkeypatch=monkeypatch)

    TasksService(db, org_id).approve_step(task_id=task.id, acting_user_id=None)
    # A second decision against the once-decided gate is a 409, never a
    # silent overwrite (D-PH5: one decider per gated step).
    with pytest.raises(TaskStateError) as excinfo:
        TasksService(db, org_id).reject_step(task_id=task.id, acting_user_id=None)
    assert excinfo.value.http_status == 409
