"""employee_skills / employee_tools / employee_permissions (Phase 3 business data)

Revision ID: b20000000005
Revises: b20000000004
Create Date: 2026-08-13

Backend Schema §7 + TOOL-04 + EMP-02: the backend-owned employee policy
registries. Every child row references its employee through the composite FK
(organization_id, employee_id) -> ai_employees(organization_id, id), which
makes a cross-tenant employee reference physically impossible. Additive.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b20000000005"
down_revision: Union[str, Sequence[str], None] = "b20000000004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> sa.JSON:
    """Mirror the model's JSONB-on-PostgreSQL / JSON-elsewhere variant."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create employee_skills, employee_tools, employee_permissions."""
    op.create_table(
        "employee_skills",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("skill_key", sa.String(60), nullable=False),
        sa.Column("skill_name", sa.String(120), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("config", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_employee_skills_org_employee",
        ),
        sa.UniqueConstraint(
            "organization_id", "employee_id", "skill_key", name="uq_employee_skills_org_emp_key"
        ),
    )
    op.create_index(
        "ix_employee_skills_org_employee", "employee_skills", ["organization_id", "employee_id"]
    )

    op.create_table(
        "employee_tools",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("tool_key", sa.String(60), nullable=False),
        sa.Column("tool_name", sa.String(120), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "risk_level",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'MEDIUM'"),
        ),
        sa.Column("config", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_employee_tools_org_employee",
        ),
        sa.UniqueConstraint(
            "organization_id", "employee_id", "tool_key", name="uq_employee_tools_org_emp_key"
        ),
        sa.CheckConstraint(
            "risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="chk_employee_tools_risk",
        ),
    )
    op.create_index(
        "ix_employee_tools_org_employee", "employee_tools", ["organization_id", "employee_id"]
    )

    op.create_table(
        "employee_permissions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("permission_key", sa.String(120), nullable=False),
        sa.Column(
            "permission_type",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'APPROVAL'"),
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("config", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_employee_permissions_org_employee",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "employee_id",
            "permission_key",
            name="uq_employee_permissions_org_emp_key",
        ),
        sa.CheckConstraint(
            "permission_type IN ('AUTO', 'APPROVAL', 'MANUAL', 'DENIED')",
            name="chk_employee_permissions_type",
        ),
    )
    op.create_index(
        "ix_employee_permissions_org_employee",
        "employee_permissions",
        ["organization_id", "employee_id"],
    )


def downgrade() -> None:
    """Drop employee policy tables (reverse dependency order)."""
    op.drop_index(
        "ix_employee_permissions_org_employee", table_name="employee_permissions"
    )
    op.drop_table("employee_permissions")
    op.drop_index("ix_employee_tools_org_employee", table_name="employee_tools")
    op.drop_table("employee_tools")
    op.drop_index("ix_employee_skills_org_employee", table_name="employee_skills")
    op.drop_table("employee_skills")
