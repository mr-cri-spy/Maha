"""Task Execution Foundation (Phase 5, EMP-01) — plans, tasks, task_steps, task_runs.

Revision ID: b50000000001
Revises: b40000000002
Create Date: 2026-08-13

Backend Schema §9 / DB-10: the plan/task/step/run foundation for the Goal ->
Plan -> Controlled-Execution loop (docs/PHASE_5_TASK_EXECUTION_PLAN.md §7).

- `plans`       — the model-generated, human-approved artifact for one goal
                  (D-PH5-PLANS). `generation_status` tracks the async planner
                  JOB (PENDING/GENERATING/COMPLETED/FAILED); `status` is the
                  lifecycle and only moves with a human (DRAFT/APPROVED/
                  REJECTED/SUPERSEDED). One live (non-terminal) plan per goal
                  via a partial unique index.
- `tasks`       — work materialized from an approved plan. Bound to goal/plan/
                  employee; `depends_on` is a JSONB list of same-org task ids
                  (Phase 8 owns the full dependency engine).
- `task_steps`  — an executable unit (ai_generate AUTO | controlled_action
                  approval-gated placeholder, NEVER executed in Phase 5). Child
                  of a task via the composite (organization_id, task_id) FK so a
                  step can never reference another org's task.
- `task_runs`   — one execution attempt per task; the run row is created BEFORE
                  enqueue and its id IS the worker's execution identity. Unique
                  (organization_id, task_id, run_number) is the DB backstop
                  against a second row for the same attempt (TR-08).

Tenant isolation mirrors Phases 3-4: `organization_id` NOT NULL + CASCADE on
every row; composite FKs keep children tenant-locked. Additive only — no
existing table or constraint is altered (fully reversible downgrade).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b50000000001"
down_revision: Union[str, Sequence[str], None] = "b40000000002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> sa.JSON:
    """Mirror the model's JSONB-on-PostgreSQL / JSON-elsewhere variant."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create the four Phase 5 task-engine tables."""
    op.create_table(
        "plans",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("goal_id", sa.Integer(), nullable=True),
        sa.Column("employee_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
        ),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("plan_json", _jsonb(), nullable=True),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "generation_status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column("generation_error", _jsonb(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["ai_employees.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_plans_org_employee",
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name="uq_plans_org_id"
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'APPROVED', 'REJECTED', 'SUPERSEDED')",
            name="chk_plans_status",
        ),
        sa.CheckConstraint(
            "generation_status IN ('PENDING', 'GENERATING', 'COMPLETED', 'FAILED')",
            name="chk_plans_generation_status",
        ),
        sa.CheckConstraint("version >= 1", name="chk_plans_version"),
    )
    op.create_index(
        "ix_plans_org_status", "plans", ["organization_id", "status"]
    )
    op.create_index(
        "ix_plans_org_goal", "plans", ["organization_id", "goal_id"]
    )
    op.create_index(
        "uq_plans_one_live_per_goal",
        "plans",
        ["organization_id", "goal_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('REJECTED', 'SUPERSEDED')"),
    )

    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("goal_id", sa.Integer(), nullable=True),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column("employee_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "task_type",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'GENERATION'"),
        ),
        sa.Column(
            "priority",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'MEDIUM'"),
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'PLANNED'"),
        ),
        sa.Column("depends_on", _jsonb(), nullable=True),
        sa.Column(
            "position",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"], ["goals.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["plans.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["ai_employees.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_tasks_org_employee",
        ),
        sa.UniqueConstraint(
            "organization_id", "id", name="uq_tasks_org_id"
        ),
        sa.UniqueConstraint(
            "organization_id", "plan_id", "position",
            name="uq_tasks_org_plan_position",
        ),
        sa.CheckConstraint(
            "task_type IN ('GENERATION', 'ACTION')", name="chk_tasks_type"
        ),
        sa.CheckConstraint(
            "priority IN ('LOW', 'MEDIUM', 'HIGH', 'URGENT')",
            name="chk_tasks_priority",
        ),
        sa.CheckConstraint(
            "status IN ('PLANNED', 'QUEUED', 'RUNNING', 'WAITING_APPROVAL',"
            " 'DEFERRED', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="chk_tasks_status",
        ),
        sa.CheckConstraint("position >= 1", name="chk_tasks_position_ge_one"),
    )
    op.create_index("ix_tasks_org_status", "tasks", ["organization_id", "status"])
    op.create_index("ix_tasks_org_goal", "tasks", ["organization_id", "goal_id"])
    op.create_index("ix_tasks_org_plan", "tasks", ["organization_id", "plan_id"])
    op.create_index("ix_tasks_org_employee", "tasks", ["organization_id", "employee_id"])

    op.create_table(
        "task_steps",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("action_type", sa.String(30), nullable=False),
        sa.Column(
            "input_json",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column("result_json", _jsonb(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "approval_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("approval_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_decision", sa.String(20), nullable=True),
        sa.Column("approved_by_user_id", sa.Integer(), nullable=True),
        sa.Column("approval_decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "execution_deferred",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "task_id"],
            ["tasks.organization_id", "tasks.id"],
            ondelete="CASCADE",
            name="fk_task_steps_org_task",
        ),
        sa.UniqueConstraint(
            "organization_id", "task_id", "position",
            name="uq_task_steps_org_task_pos",
        ),
        sa.CheckConstraint(
            "action_type IN ('ai_generate', 'controlled_action')",
            name="chk_task_steps_action",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'WAITING_APPROVAL', 'APPROVED',"
            " 'COMPLETED', 'FAILED', 'SKIPPED', 'CANCELLED')",
            name="chk_task_steps_status",
        ),
        sa.CheckConstraint(
            "approval_decision IS NULL"
            " OR approval_decision IN ('APPROVED', 'REJECTED')",
            name="chk_task_steps_approval_decision",
        ),
        sa.CheckConstraint("position >= 1", name="chk_task_steps_position_ge_one"),
    )
    op.create_index("ix_task_steps_org_task", "task_steps", ["organization_id", "task_id"])

    op.create_table(
        "task_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("run_number", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'QUEUED'"),
        ),
        sa.Column(
            "trigger",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'MANUAL'"),
        ),
        sa.Column("provider", sa.String(60), nullable=True),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column(
            "input_tokens",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "output_tokens",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "total_tokens",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "latency_ms",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "estimated_cost_usd",
            sa.Numeric(14, 8),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "task_id"],
            ["tasks.organization_id", "tasks.id"],
            ondelete="CASCADE",
            name="fk_task_runs_org_task",
        ),
        sa.UniqueConstraint(
            "organization_id", "task_id", "run_number",
            name="uq_task_runs_org_task_run",
        ),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="chk_task_runs_status",
        ),
        sa.CheckConstraint(
            "trigger IN ('MANUAL', 'RETRY', 'PLAN_START')",
            name="chk_task_runs_trigger",
        ),
        sa.CheckConstraint("run_number >= 1", name="chk_task_runs_run_ge_one"),
        sa.CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND total_tokens >= 0",
            name="chk_task_runs_tokens_ge_zero",
        ),
        sa.CheckConstraint(
            "latency_ms >= 0 AND estimated_cost_usd >= 0",
            name="chk_task_runs_cost_latency_ge_zero",
        ),
    )
    op.create_index("ix_task_runs_org_task", "task_runs", ["organization_id", "task_id"])
    op.create_index("ix_task_runs_org_status", "task_runs", ["organization_id", "status"])


def downgrade() -> None:
    """Drop only the four Phase 5 tables (reverse dependency order)."""
    op.drop_table("task_steps")
    op.drop_table("task_runs")
    op.drop_table("tasks")
    op.drop_table("plans")
