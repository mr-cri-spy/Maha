"""usage_records (Phase 4 AI usage metering)

Revision ID: b40000000001
Revises: b20000000006
Create Date: 2026-08-13

Phase 4 plan §5.3 (O-P4-USAGE): the canonical per-call AI metering table.
Records every provider request (success or failure-with-code) with tokens,
latency, estimated cost, and a privacy-aware data_sent_summary. Uses a BIGINT
primary key for the expected high volume (O-P3-BIGINT). Purely additive — no
existing table is modified, so this migration is forward- and backward-safe.

Deliberate scope (plan §4.35): this is NOT a billing table; billing/
subscriptions are deferred to Phase 18.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b40000000001"
down_revision: Union[str, Sequence[str], None] = "b20000000006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> sa.JSON:
    """Mirror the model's JSONB-on-PostgreSQL / JSON-elsewhere variant."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create usage_records (append-only; no existing-table changes)."""
    op.create_table(
        "usage_records",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("ai_employee_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(60), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("operation", sa.String(40), nullable=False),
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
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'ok'"),
        ),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("data_sent_summary", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        # FKs (bodies preserved for clarity).
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["organization_id", "ai_employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_usage_records_org_employee",
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'failed', 'blocked', 'denied', 'budget')",
            name="chk_usage_records_status",
        ),
        sa.CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND total_tokens >= 0",
            name="chk_usage_records_tokens_ge_zero",
        ),
        sa.CheckConstraint(
            "latency_ms >= 0 AND estimated_cost_usd >= 0",
            name="chk_usage_records_cost_latency_ge_zero",
        ),
    )
    op.create_index(
        "ix_usage_records_org_created",
        "usage_records",
        ["organization_id", "created_at"],
    )
    op.create_index(
        "ix_usage_records_org_employee_created",
        "usage_records",
        ["organization_id", "ai_employee_id", "created_at"],
    )
    op.create_index("ix_usage_records_request_id", "usage_records", ["request_id"])
    op.create_index("ix_usage_records_employee_id", "usage_records", ["ai_employee_id"])
    op.create_index("ix_usage_records_user_id", "usage_records", ["user_id"])
    op.create_index("ix_usage_records_org_id", "usage_records", ["organization_id"])


def downgrade() -> None:
    """Drop usage_records (additive-only; safe to reverse)."""
    op.drop_index("ix_usage_records_org_id", table_name="usage_records")
    op.drop_index("ix_usage_records_user_id", table_name="usage_records")
    op.drop_index("ix_usage_records_employee_id", table_name="usage_records")
    op.drop_index("ix_usage_records_request_id", table_name="usage_records")
    op.drop_index(
        "ix_usage_records_org_employee_created", table_name="usage_records"
    )
    op.drop_index("ix_usage_records_org_created", table_name="usage_records")
    op.drop_table("usage_records")