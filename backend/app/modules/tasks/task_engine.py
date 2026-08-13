"""TaskEngine — the worker-side execution walk (Phase 5 §2, §5, §8, §14, §15).

The engine is the executor, never the decider. A job carries identifiers only;
this module re-validates EVERYTHING in the database before acting:

- the run is claimed atomically by `run_id` (CAS QUEUED->RUNNING); a duplicate
  delivery re-attaches to the SAME run and no-ops (§13 idempotency, §14);
- the task is claimed QUEUED->RUNNING by conditional update;
- every step is re-checked by the `ExecutionGate` (employee ACTIVE, policy step
  decision, action-type allowlist) and budget is re-preflighted by the shared
  runtime for each `ai_generate` step.

Step semantics (D-PH5-GATE-APPROVED):
- `ai_generate` AUTO steps run through `AIEmployeeRuntime.generate()` (always
  metered) and become COMPLETED with their result + tokens on the run.
- `controlled_action` steps stop at the gate: WAITING_APPROVAL. The attempt run
  terminates COMPLETED (it did all the usable work of this attempt); the TASK
  carries WAITING_APPROVAL. Approval later resumes or defers (§4.3).
- Completion guard: a task is COMPLETED only when every step is COMPLETED or
  SKIPPED and none are APPROVED-deferred; any deferred step -> DEFERRED.

Failure & recovery: per-step commits make a worker crash recoverable; the
reconcile sweep fails stale RUNNING runs (RUN_STALE). At a failure/cancellation
the remaining PENDING steps are marked SKIPPED (§4.2).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.tasks import Task, TaskStep
from app.modules.ai.factory import build_gateway
from app.modules.ai.runtime import AIEmployeeRuntime
from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.tasks.errors import ExecutionGateError
from app.modules.tasks.execution_gate import ExecutionGate, StepAuthorization
from app.modules.tasks.repositories import RunsRepository, TasksRepository
from app.modules.tasks.state_machine import StateMachine
from config.logging import get_logger

logger = get_logger(__name__)

_DENIED_CODES = {"APPROVAL": "GATED_STEP", "DENIED": "POLICY_DENIED"}


class TaskEngine:
    """Worker execution walk over one task_run."""

    def __init__(self, db: Session, *, role_marker: str | None = None) -> None:
        self._db = db
        self._marker = role_marker or "worker"
        self._runtime: AIEmployeeRuntime | None = None

    # --- runtime lazily built over the session --------------------------------
    def _ai_runtime(self) -> AIEmployeeRuntime:
        if self._runtime is None:
            self._runtime = AIEmployeeRuntime(self._db, gateway=build_gateway())
        return self._runtime

    # --- helpers --------------------------------------------------------------
    def _audit(
        self,
        *,
        action: str,
        resource_type: str,
        resource_id: str,
        organization_id: int,
        user_id: int | None,
        details: dict[str, Any] | None = None,
    ) -> None:
        record_audit(
            self._db,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            organization_id=organization_id,
            user_id=user_id,
            details={**(details or {}), "actor": self._marker},
        )

    def _step_cas(
        self, step_id: int, *, organization_id: int, from_status: str, to_status: str
    ) -> bool:
        result = self._db.execute(
            update(TaskStep)
            .where(
                TaskStep.id == step_id,
                TaskStep.organization_id == organization_id,
                TaskStep.status == from_status,
            )
            .values(status=to_status)
        )
        return (getattr(result, "rowcount", 0) or 0) == 1

    def _pending_steps(self, *, organization_id: int, task_id: int) -> list[TaskStep]:
        return (
            self._db.query(TaskStep)
            .filter(
                TaskStep.organization_id == organization_id,
                TaskStep.task_id == task_id,
            )
            .order_by(TaskStep.position.asc())
            .all()
        )

    # --- the walk --------------------------------------------------------------
    def run(
        self,
        *,
        organization_id: int,
        task_id: int,
        run_id: int,
        run_number: int,
        requested_by_user_id: int | None = None,
    ) -> None:
        """Execute one attempt (one task_run) after re-validating in-DB."""
        tasks = TasksRepository(self._db, organization_id)
        runs = RunsRepository(self._db, organization_id)

        task = tasks.get(task_id)
        if task is None:
            return  # task deleted -> no-op
        run = runs.get(task_id, run_id)
        if run is None:
            return  # run row gone -> no-op (never fabricate an attempt)

        # Idempotency anchor: CAS-claim the EXACT run by id. A duplicate
        # delivery for this run_id loses the claim and resolves to the SAME run.
        if not runs.claim(task_id, run_id):
            return
        # Task claim: QUEUED -> RUNNING. If the task already moved, decide what
        # happened before proceeding:
        # - CANCELLED: the user cancelled while queued -> close this run.
        # - RUNNING: an approval-resumed continuation already released the task
        #   to RUNNING (WAITING_APPROVAL resume), so this attempt may proceed.
        # - anything else: the task diverged from this attempt -> fail the run.
        if not tasks.set_status_cas(task.id, from_status="QUEUED", to_status="RUNNING"):
            # Re-read the CURRENT task row: the object loaded above may be stale
            # if the task moved after this attempt loaded it (§14).
            self._db.refresh(task)
            if task.status == "CANCELLED":
                runs.set_status_cas(
                    task.id, run_id, from_status="RUNNING", to_status="CANCELLED"
                )
                run.finished_at = datetime.now(UTC)
                self._db.commit()
                return
            if task.status != "RUNNING":
                runs.set_status_cas(
                    task.id, run_id, from_status="RUNNING", to_status="FAILED"
                )
                run.error_code = "TASK_STATE_DIVERGED"
                run.finished_at = datetime.now(UTC)
                self._db.commit()
                return

        run.claimed_by = self._marker
        self._db.commit()
        self._db.refresh(run)

        self._audit(
            action=events.TASK_STARTED,
            resource_type="task",
            resource_id=str(task.id),
            organization_id=organization_id,
            user_id=requested_by_user_id,
            details={"run_id": run_id, "run_number": run_number},
        )
        self._audit(
            action=events.TASK_RUN_STARTED,
            resource_type="task_run",
            resource_id=str(run_id),
            organization_id=organization_id,
            user_id=requested_by_user_id,
            details={"task_id": task.id, "run_number": run_number},
        )

        gate = ExecutionGate(self._db)
        for step in self._pending_steps(organization_id=organization_id, task_id=task.id):
            self._db.refresh(task)
            if task.status != "RUNNING":
                break  # cooperative cancel observed at the step boundary
            terminated = self._process_step(
                gate=gate,
                task=task,
                run=run,
                step=step,
                organization_id=organization_id,
                user_id=requested_by_user_id,
            )
            if terminated:
                return

        self._finish(
            task=task,
            run=run,
            organization_id=organization_id,
            user_id=requested_by_user_id,
        )

    def _process_step(
        self,
        *,
        gate: ExecutionGate,
        task: Any,
        run: Any,
        step: Any,
        organization_id: int,
        user_id: int | None,
    ) -> bool:
        """Handle one step. Returns True when the attempt must stop."""
        if step.status in ("COMPLETED", "APPROVED", "SKIPPED", "CANCELLED", "FAILED"):
            return False

        started_at = datetime.now(UTC)
        if not self._step_cas(
            step.id, organization_id=organization_id, from_status="PENDING", to_status="RUNNING"
        ):
            return False
        self._db.refresh(step)
        step.started_at = started_at
        run.claimed_at = started_at  # renew the lease while the worker is alive
        self._db.commit()

        self._audit(
            action=events.TASK_STEP_STARTED,
            resource_type="task_step",
            resource_id=str(step.id),
            organization_id=organization_id,
            user_id=user_id,
            details={
                "task_id": task.id,
                "position": step.position,
                "action_type": step.action_type,
            },
        )

        authorization: StepAuthorization
        try:
            authorization = gate.authorize_step(
                task=task, run=run, step=step, employee_id=task.employee_id
            )
        except ExecutionGateError as exc:
            # A gate VIOLATION (missing/inactive employee, unclaimed run,
            # unknown action) is a definitive denial, not a transient infra
            # error — fail the attempt here instead of retrying forever (§5 §6).
            return self._fail_step(
                task=task,
                run=run,
                step=step,
                organization_id=organization_id,
                user_id=user_id,
                error_code=exc.code,
            )

        if authorization.gate == "DENIED":
            return self._fail_step(
                task=task,
                run=run,
                step=step,
                organization_id=organization_id,
                user_id=user_id,
                error_code=_DENIED_CODES["DENIED"],
            )

        if authorization.gate == "APPROVAL":
            # Gated step: hold the task at WAITING_APPROVAL; this attempt's run
            # has done all its usable work and terminates COMPLETED (§4.3).
            step.status = StateMachine.transition_step(step.status, "wait_approval")
            step.approval_required = True
            step.approval_requested_at = datetime.now(UTC)
            self._db.commit()
            task.status = StateMachine.transition_task(task.status, "wait_approval")
            self._db.commit()
            run.status = StateMachine.transition_run(run.status, "complete")
            run.finished_at = datetime.now(UTC)
            self._db.commit()
            self._audit(
                action=events.TASK_STEP_APPROVAL_REQUESTED,
                resource_type="task_step",
                resource_id=str(step.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"task_id": task.id, "position": step.position},
            )
            self._audit(
                action=events.TASK_STATUS_CHANGED,
                resource_type="task",
                resource_id=str(task.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"from": "RUNNING", "to": "WAITING_APPROVAL"},
            )
            return True

        # AUTO gate: execute the ai_generate step through the shared runtime.
        instruction = str((step.input_json or {}).get("instruction") or step.action_type)
        try:
            result = self._ai_runtime().generate(
                organization_id=organization_id,
                employee_id=task.employee_id,
                user_request=instruction,
                user_id=user_id,
            )
        except Exception as exc:  # noqa: BLE001 - typed AIError or infra failure
            return self._fail_step(
                task=task,
                run=run,
                step=step,
                organization_id=organization_id,
                user_id=user_id,
                error_code=gate.provider_error_code(exc),
            )

        step.status = StateMachine.transition_step(step.status, "complete")
        step.finished_at = datetime.now(UTC)
        step.result_json = {
            "text": result.text,
            "estimated_cost_usd": str(result.estimated_cost_usd),
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
            "total_tokens": result.usage.total_tokens,
        }
        run.input_tokens += result.usage.input_tokens
        run.output_tokens += result.usage.output_tokens
        run.total_tokens += result.usage.total_tokens
        run.latency_ms += int(result.meta.get("latency_ms", 0))
        run.estimated_cost_usd += result.estimated_cost_usd
        run.provider = result.provider
        run.model = result.model
        run.request_id = result.request_id
        self._db.commit()
        self._audit(
            action=events.TASK_STEP_COMPLETED,
            resource_type="task_step",
            resource_id=str(step.id),
            organization_id=organization_id,
            user_id=user_id,
            details={"task_id": task.id, "position": step.position},
        )
        return False

    def _fail_step(
        self,
        *,
        task: Any,
        run: Any,
        step: Any,
        organization_id: int,
        user_id: int | None,
        error_code: str,
    ) -> bool:
        """Mark a step failed; cascade task + run FAILED; skip remaining PENDING.

        The worker only DISPOSES of state it owns: the step was CAS'd to RUNNING
        by this attempt, so it is failed unconditionally. The run and the task
        are failed with conditional writes, so a concurrent cancellation or the
        reconcile sweep that already closed them is never overwritten — the
        cooperative cancel/reconcile truth always wins (§14).
        """
        runs = RunsRepository(self._db, organization_id)
        tasks = TasksRepository(self._db, organization_id)
        now = datetime.now(UTC)
        step.status = "FAILED"
        step.error_code = error_code
        step.finished_at = now

        run_failed = runs.set_status_cas(
            task.id, run.id, from_status="RUNNING", to_status="FAILED"
        )
        task_failed = False
        if run_failed:
            run.error_code = error_code
            run.finished_at = now
            task_failed = tasks.set_status_cas(
                task.id, from_status="RUNNING", to_status="FAILED"
            )
        self._skip_pending_steps(task, organization_id)
        self._db.commit()

        if run_failed:
            self._audit(
                action=events.TASK_STEP_FAILED,
                resource_type="task_step",
                resource_id=str(step.id),
                organization_id=organization_id,
                user_id=user_id,
                details={
                    "task_id": task.id,
                    "position": step.position,
                    "error_code": error_code,
                },
            )
            self._audit(
                action=events.TASK_RUN_FAILED,
                resource_type="task_run",
                resource_id=str(run.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"task_id": task.id, "error_code": error_code},
            )
        if task_failed:
            self._audit(
                action=events.TASK_FAILED,
                resource_type="task",
                resource_id=str(task.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"error_code": error_code},
            )
        return True

    def _skip_pending_steps(self, task_row: Task, organization_id: int) -> None:
        """Mark not-yet-reached PENDING steps as SKIPPED (short-circuit, §4.2)."""
        pending = self._db.query(TaskStep).filter(
            TaskStep.organization_id == organization_id,
            TaskStep.task_id == task_row.id,
            TaskStep.status == "PENDING",
        )
        for step in pending:
            step.status = "SKIPPED"

    def _finish(
        self,
        *,
        task: Any,
        run: Any,
        organization_id: int,
        user_id: int | None,
    ) -> None:
        """Compute the terminal task state for the finished attempt (guard §4).

        The worker only CLOSES state it owns: the run and the task are
        terminalized with conditional writes, so a concurrent cancel or the
        reconcile sweep that already moved either row is never overwritten (§14).
        """
        runs = RunsRepository(self._db, organization_id)
        tasks = TasksRepository(self._db, organization_id)
        now = datetime.now(UTC)

        # Cooperative cancel / concurrent terminal already moved the task: close
        # this attempt without overwriting the DB truth.
        if task.status != "RUNNING":
            if task.status == "CANCELLED":
                runs.set_status_cas(
                    task.id, run.id, from_status="RUNNING", to_status="CANCELLED"
                )
                run.finished_at = now
                self._skip_pending_steps(task, organization_id)
                self._db.commit()
            return

        steps = self._pending_steps(organization_id=organization_id, task_id=task.id)
        any_failed = any(s.status == "FAILED" for s in steps)
        any_deferred = any(getattr(s, "execution_deferred", False) for s in steps)

        if any_failed:
            if not runs.set_status_cas(
                task.id, run.id, from_status="RUNNING", to_status="FAILED"
            ):
                return
            run.error_code = "STEP_FAILED"
            run.finished_at = now
            task_failed = tasks.set_status_cas(
                task.id, from_status="RUNNING", to_status="FAILED"
            )
            self._skip_pending_steps(task, organization_id)
            self._db.commit()
            self._audit(
                action=events.TASK_RUN_FAILED,
                resource_type="task_run",
                resource_id=str(run.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"task_id": task.id, "error_code": "STEP_FAILED"},
            )
            if task_failed:
                self._audit(
                    action=events.TASK_FAILED,
                    resource_type="task",
                    resource_id=str(task.id),
                    organization_id=organization_id,
                    user_id=user_id,
                    details={"error_code": "STEP_FAILED"},
                )
            return

        if not runs.set_status_cas(
            task.id, run.id, from_status="RUNNING", to_status="COMPLETED"
        ):
            return  # run already terminal (e.g. reconcile felled it) — leave it
        run.finished_at = now

        if any_deferred:
            task_closed = tasks.set_status_cas(
                task.id, from_status="RUNNING", to_status="DEFERRED"
            )
            self._db.commit()
            if task_closed:
                self._audit(
                    action=events.TASK_STATUS_CHANGED,
                    resource_type="task",
                    resource_id=str(task.id),
                    organization_id=organization_id,
                    user_id=user_id,
                    details={"from": "RUNNING", "to": "DEFERRED"},
                )
            self._audit(
                action=events.TASK_RUN_COMPLETED,
                resource_type="task_run",
                resource_id=str(run.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"task_id": task.id, "run_number": run.run_number},
            )
            return

        task_closed = tasks.set_status_cas(
            task.id, from_status="RUNNING", to_status="COMPLETED"
        )
        self._db.commit()
        if task_closed:
            self._audit(
                action=events.TASK_RUN_COMPLETED,
                resource_type="task_run",
                resource_id=str(run.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"task_id": task.id, "run_number": run.run_number},
            )
            self._audit(
                action=events.TASK_COMPLETED,
                resource_type="task",
                resource_id=str(task.id),
                organization_id=organization_id,
                user_id=user_id,
                details={"status": "COMPLETED"},
            )


__all__ = ["TaskEngine"]
