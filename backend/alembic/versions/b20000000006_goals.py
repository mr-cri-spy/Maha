"""goals (Phase 3 business data)

Revision ID: b20000000006
Revises: b20000000005
Create Date: 2026-08-13

Backend Schema §8: business objectives, the anchor of the Goal -> Plan ->
Tasks loop. Organization-scoped; optionally bound to an AI employee via the
composite (organization_id, employee_id) FK so a goal can only target an
employee of the SAME organization. Tasks/task_steps/task_runs stay deferred to
Phase 8. Additive, backward compatible.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b20000000006"
down_revision: Union[str, Sequence[str], None] = "b20000000005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> sa.JSON:
    """Mirror the model's JSONB-on-PostgreSQL / JSON-elsewhere variant."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create goals."""
    op.create_table(
        "goals",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("employee_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("objective_type", sa.String(80), nullable=False),
        sa.Column("target_value", sa.Numeric(14, 2), nullable=True),
        sa.Column("current_value", sa.Numeric(14, 2), nullable=True),
        sa.Column("unit", sa.String(40), nullable=True),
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
            server_default=sa.text("'DRAFT'"),
        ),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "source",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'MANUAL'"),
        ),
        sa.Column("milestones", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["ai_employees.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_goals_org_employee",
        ),
        sa.CheckConstraint(
            "priority IN ('LOW', 'MEDIUM', 'HIGH', 'URGENT')", name="chk_goals_priority"
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'PAUSED', 'COMPLETED', 'CANCELLED')",
            name="chk_goals_status",
        ),
        sa.CheckConstraint(
            "source IN ('MANUAL', 'AI', 'CHAT', 'IMPORTED')", name="chk_goals_source"
        ),
        sa.CheckConstraint(
            "target_value IS NULL OR target_value >= 0", name="chk_goals_target_ge_zero"
        ),
    )
    op.create_index("ix_goals_org_id", "goals", ["organization_id"])
    op.create_index("ix_goals_org_status", "goals", ["organization_id", "status"])
    op.create_index("ix_goals_org_employee", "goals", ["organization_id", "employee_id"])
    op.create_index("ix_goals_org_priority", "goals", ["organization_id", "priority"])
    op.create_index("ix_goals_org_deadline", "goals", ["organization_id", "deadline"])
    op.create_index("ix_goals_employee_id", "goals", ["employee_id"])
    op.create_index("ix_goals_created_by", "goals", ["created_by_user_id"])


def downgrade() -> None:
    """Drop goals."""
    op.drop_index("ix_goals_created_by", table_name="goals")
    op.drop_index("ix_goals_employee_id", table_name="goals")
    op.drop_index("ix_goals_org_deadline", table_name="goals")
    op.drop_index("ix_goals_org_priority", table_name="goals")
    op.drop_index("ix_goals_org_employee", table_name="goals")
    op.drop_index("ix_goals_org_status", table_name="goals")
    op.drop_index("ix_goals_org_id", table_name="goals")
    op.drop_table("goals")
