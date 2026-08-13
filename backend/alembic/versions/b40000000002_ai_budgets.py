"""Organization + employee AI daily budget ledgers (review decision 1).

Revision ID: b40000000002
Revises: b40000000001
Create Date: 2026-08-13

Review decision 1: two distinct backend-enforced daily AI limits — the
organization-wide aggregate ceiling (hard upper bound across ALL employees) and
the per-employee ceiling. The ceilings themselves were already projectable:
the org ceiling is NEW here (organizations.ai_daily_budget_usd) while the
employee ceiling lives in the validated configuration JSONB. These columns add
the DB-truth enforcement ledgers (cumulative reserved spend + the UTC day the
counter belongs to) plus the org ceiling storage.

Additive only: new columns + one CHECK; no existing rows are rewritten, no
existing constraint is relaxed. Backward-compatible (DB-08).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b40000000002"
down_revision: Union[str, Sequence[str], None] = "b40000000001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the org AI budget ceiling + org/employee enforcement ledgers."""
    op.add_column(
        "organizations",
        sa.Column(
            "ai_daily_budget_usd",
            sa.Numeric(14, 8),
            nullable=False,
            server_default=sa.text("25.0"),
        ),
    )
    op.add_column(
        "organizations",
        sa.Column(
            "ai_daily_spent_usd",
            sa.Numeric(14, 8),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "organizations",
        sa.Column("ai_daily_spent_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "ai_employees",
        sa.Column(
            "ai_daily_spent_usd",
            sa.Numeric(14, 8),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "ai_employees",
        sa.Column("ai_daily_spent_date", sa.Date(), nullable=True),
    )
    op.create_check_constraint(
        "chk_organizations_ai_budget_ge_zero",
        "organizations",
        "ai_daily_budget_usd >= 0",
    )
    op.create_check_constraint(
        "chk_organizations_ai_spent_ge_zero",
        "organizations",
        "ai_daily_spent_usd >= 0",
    )
    op.create_check_constraint(
        "chk_ai_employees_ai_spent_ge_zero",
        "ai_employees",
        "ai_daily_spent_usd >= 0",
    )


def downgrade() -> None:
    """Drop the added columns + constraints (additive-only reversal)."""
    op.drop_constraint(
        "chk_ai_employees_ai_spent_ge_zero", "ai_employees", type_="check"
    )
    op.drop_column("ai_employees", "ai_daily_spent_date")
    op.drop_column("ai_employees", "ai_daily_spent_usd")
    op.drop_constraint(
        "chk_organizations_ai_spent_ge_zero", "organizations", type_="check"
    )
    op.drop_constraint(
        "chk_organizations_ai_budget_ge_zero", "organizations", type_="check"
    )
    op.drop_column("organizations", "ai_daily_spent_date")
    op.drop_column("organizations", "ai_daily_spent_usd")
    op.drop_column("organizations", "ai_daily_budget_usd")