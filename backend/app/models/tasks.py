"""Task engine models (Phase 5 — Backend Schema §9, DB-10, EMP-01).

Four tables form the foundation the Execution Engine and Approval Engine build
on in later phases:

- `plans`      — the model-generated, human-approved artifact for one goal
                 (planning gate). `generation_status` tracks the async planner
                 JOB; `status` is the lifecycle and only moves with a human.
- `tasks`      — a unit of work materialized from an approved plan (or, later,
                 from chat). Child of a goal, optionally bound to an employee.
- `task_steps` — an executable unit: `ai_generate` (auto) or `controlled_action`
                 (approval-gated placeholder; NEVER executed in Phase 5).
- `task_runs`  — one execution attempt per task. The run row is created BEFORE
                 enqueue and its id is the worker's execution identity.

Tenant isolation follows the established pattern: `organization_id` on every
row with CASCADE; `task_steps`/`task_runs` are attached to their task through
the composite FK `(organization_id, task_id)` so a step can never reference
another organization's task. Plans/tasks optionally bind an employee through
the `fk_*_org_employee` composite FK (mirroring goals). All controlled values
are DB CHECK-backed by `app/models/constants.py`.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    CreatedByMixin,
    IntPkMixin,
    TenantMixin,
    TimestampMixin,
    jsonb_column,
)
from app.models.constants import (
    ACTION_TYPES,
    APPROVAL_DECISIONS,
    GENERATION_STATUSES,
    PLAN_STATUSES,
    RUN_TRIGGERS,
    TASK_PRIORITIES,
    TASK_RUN_STATUSES,
    TASK_STATUSES,
    TASK_STEP_STATUSES,
    TASK_TYPES,
)


def _enum_check(values: tuple[str, ...]) -> str:
    """Render a CHECK predicate string for a set of string constants."""
    return ", ".join(f"'{value}'" for value in values)


class Plan(IntPkMixin, TimestampMixin, TenantMixin, CreatedByMixin, Base):
    """A structured, model-generated artifact bound to one goal (§3)."""

    __tablename__ = "plans"
    __table_args__ = (
        # Composite unique key so task_steps-style FKs can target this table.
        UniqueConstraint("organization_id", "id", name="uq_plans_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_plans_org_employee",
        ),
        Index("ix_plans_org_status", "organization_id", "status"),
        Index("ix_plans_org_goal", "organization_id", "goal_id"),
        # One live plan per goal: a REJECTED or SUPERSEDED plan is terminal and
        # no longer blocks a new shell for the same goal (§13).
        Index(
            "uq_plans_one_live_per_goal",
            "organization_id",
            "goal_id",
            unique=True,
            postgresql_where=text("status NOT IN ('REJECTED', 'SUPERSEDED')"),
            sqlite_where=text("status NOT IN ('REJECTED', 'SUPERSEDED')"),
        ),
        CheckConstraint(f"status IN ({_enum_check(PLAN_STATUSES)})", name="chk_plans_status"),
        CheckConstraint(
            f"generation_status IN ({_enum_check(GENERATION_STATUSES)})",
            name="chk_plans_generation_status",
        ),
        CheckConstraint("version >= 1", name="chk_plans_version"),
    )

    goal_id: Mapped[int | None] = mapped_column(
        ForeignKey("goals.id", ondelete="CASCADE"), nullable=True, index=True
    )
    employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_employees.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_json: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    # Async planner JOB progress — never a lifecycle state (§5, §15).
    generation_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default=text("'PENDING'"),
    )
    generation_error: Mapped[dict[str, Any] | None] = mapped_column(
        jsonb_column(), nullable=True
    )
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Task(IntPkMixin, TimestampMixin, TenantMixin, CreatedByMixin, Base):
    """A unit of work materialized from an approved plan (§3)."""

    __tablename__ = "tasks"
    __table_args__ = (
        # Composite unique key targeted by task_steps/task_runs composite FKs.
        UniqueConstraint("organization_id", "id", name="uq_tasks_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_tasks_org_employee",
        ),
        # Prevent duplicate materialization when a plan approval is replayed (§13).
        UniqueConstraint(
            "organization_id", "plan_id", "position", name="uq_tasks_org_plan_position"
        ),
        Index("ix_tasks_org_status", "organization_id", "status"),
        Index("ix_tasks_org_goal", "organization_id", "goal_id"),
        Index("ix_tasks_org_plan", "organization_id", "plan_id"),
        Index("ix_tasks_org_employee", "organization_id", "employee_id"),
        CheckConstraint(f"task_type IN ({_enum_check(TASK_TYPES)})", name="chk_tasks_type"),
        CheckConstraint(
            f"priority IN ({_enum_check(TASK_PRIORITIES)})", name="chk_tasks_priority"
        ),
        CheckConstraint(f"status IN ({_enum_check(TASK_STATUSES)})", name="chk_tasks_status"),
        CheckConstraint("position >= 1", name="chk_tasks_position_ge_one"),
    )

    goal_id: Mapped[int | None] = mapped_column(
        ForeignKey("goals.id", ondelete="CASCADE"), nullable=True, index=True
    )
    plan_id: Mapped[int | None] = mapped_column(
        ForeignKey("plans.id", ondelete="CASCADE"), nullable=True, index=True
    )
    employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_employees.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="GENERATION", server_default=text("'GENERATION'")
    )
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MEDIUM", server_default=text("'MEDIUM'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PLANNED", server_default=text("'PLANNED'")
    )
    # Minimum depends_on representation (Phase 8 owns the dependency engine).
    # JSONB list of task ids WITHIN the same org; bounds/acyclicity validated in
    # the service (§3, D-PH5-DEPS).
    depends_on: Mapped[list[Any] | None] = mapped_column(jsonb_column(), nullable=True)
    position: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaskStep(IntPkMixin, TimestampMixin, TenantMixin, Base):
    """An executable unit within a task (§4.2)."""

    __tablename__ = "task_steps"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "task_id"],
            ["tasks.organization_id", "tasks.id"],
            ondelete="CASCADE",
            name="fk_task_steps_org_task",
        ),
        UniqueConstraint(
            "organization_id", "task_id", "position", name="uq_task_steps_org_task_pos"
        ),
        Index("ix_task_steps_org_task", "organization_id", "task_id"),
        CheckConstraint(
            f"action_type IN ({_enum_check(ACTION_TYPES)})", name="chk_task_steps_action"
        ),
        CheckConstraint(
            f"status IN ({_enum_check(TASK_STEP_STATUSES)})", name="chk_task_steps_status"
        ),
        CheckConstraint(
            "approval_decision IS NULL"
            f" OR approval_decision IN ({_enum_check(APPROVAL_DECISIONS)})",
            name="chk_task_steps_approval_decision",
        ),
        CheckConstraint("position >= 1", name="chk_task_steps_position_ge_one"),
    )

    task_id: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    action_type: Mapped[str] = mapped_column(String(30), nullable=False)
    input_json: Mapped[dict[str, Any]] = mapped_column(
        jsonb_column(), nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    result_json: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Approval placeholder (the full Approval Engine is Phase 9, §6). Fields
    # live on the step so a decision is one write; `execution_deferred` is set
    # true on APPROVED because the side effect is never executed in Phase 5
    # (SEC-10) and is instead resumed by Phase 9.
    approval_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    approval_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approval_decision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    approved_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    approval_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    execution_deferred: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class TaskRun(IntPkMixin, TimestampMixin, TenantMixin, Base):
    """One execution attempt per task; id = the worker execution identity (§4.3)."""

    __tablename__ = "task_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "task_id"],
            ["tasks.organization_id", "tasks.id"],
            ondelete="CASCADE",
            name="fk_task_runs_org_task",
        ),
        # One row per attempt: the DB backstop forbidding a second row for the
        # same run_number (TR-08, §8 §13 §14).
        UniqueConstraint(
            "organization_id", "task_id", "run_number", name="uq_task_runs_org_task_run"
        ),
        Index("ix_task_runs_org_task", "organization_id", "task_id"),
        Index("ix_task_runs_org_status", "organization_id", "status"),
        CheckConstraint(
            f"status IN ({_enum_check(TASK_RUN_STATUSES)})", name="chk_task_runs_status"
        ),
        CheckConstraint(f"trigger IN ({_enum_check(RUN_TRIGGERS)})", name="chk_task_runs_trigger"),
        CheckConstraint("run_number >= 1", name="chk_task_runs_run_ge_one"),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND total_tokens >= 0",
            name="chk_task_runs_tokens_ge_zero",
        ),
        CheckConstraint(
            "latency_ms >= 0 AND estimated_cost_usd >= 0",
            name="chk_task_runs_cost_latency_ge_zero",
        ),
    )

    task_id: Mapped[int] = mapped_column(Integer, nullable=False)
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="QUEUED", server_default=text("'QUEUED'")
    )
    trigger: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MANUAL", server_default=text("'MANUAL'")
    )
    provider: Mapped[str | None] = mapped_column(String(60), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    input_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    total_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(14, 8), nullable=False, default=Decimal("0.0"), server_default=text("0")
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Worker lease (crash recovery, §15).
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


__all__ = ["Plan", "Task", "TaskRun", "TaskStep"]
