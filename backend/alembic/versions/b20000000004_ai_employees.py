"""ai_employees (Phase 3 business data)

Revision ID: b20000000004
Revises: b20000000003
Create Date: 2026-08-13

Backend Schema §7: AI employee identity + engine configuration. The composite
unique key (organization_id, id) is the tenant-safe reference target for the
employee policy rows (skills/tools/permissions) and goals. A partial unique
index enforces exactly one primary employee per organization. Additive.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b20000000004"
down_revision: Union[str, Sequence[str], None] = "b20000000003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> sa.JSON:
    """Mirror the model's JSONB-on-PostgreSQL / JSON-elsewhere variant."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create ai_employees."""
    op.create_table(
        "ai_employees",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column(
            "employee_type",
            sa.String(40),
            nullable=False,
            server_default=sa.text("'MARKETING'"),
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
        ),
        sa.Column("autonomy_level", sa.Integer(), nullable=False, server_default=sa.text("2")),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("system_instructions", sa.Text(), nullable=True),
        sa.Column("personality", _jsonb(), nullable=True),
        sa.Column("working_hours", _jsonb(), nullable=True),
        sa.Column("configuration", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_ai_employees_org_id"),
        sa.UniqueConstraint("organization_id", "name", name="uq_ai_employees_org_name"),
        sa.CheckConstraint("employee_type IN ('MARKETING')", name="chk_ai_employees_type"),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'PAUSED', 'DISABLED', 'ARCHIVED')",
            name="chk_ai_employees_status",
        ),
        sa.CheckConstraint("autonomy_level IN (1, 2, 3)", name="chk_ai_employees_autonomy"),
    )
    op.create_index("ix_ai_employees_org_id", "ai_employees", ["organization_id"])
    op.create_index("ix_ai_employees_org_status", "ai_employees", ["organization_id", "status"])
    op.create_index(
        "ix_ai_employees_created_by", "ai_employees", ["created_by_user_id"]
    )
    # Exactly one primary employee per organization (D-04).
    op.create_index(
        "uq_ai_employees_primary_org",
        "ai_employees",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )


def downgrade() -> None:
    """Drop ai_employees."""
    op.drop_index("uq_ai_employees_primary_org", table_name="ai_employees")
    op.drop_index("ix_ai_employees_created_by", table_name="ai_employees")
    op.drop_index("ix_ai_employees_org_status", table_name="ai_employees")
    op.drop_index("ix_ai_employees_org_id", table_name="ai_employees")
    op.drop_table("ai_employees")
