"""business_profiles (Phase 3 business data)

Revision ID: b20000000003
Revises: b20000000002
Create Date: 2026-08-13

Backend Schema §6: one active business profile per organization. JSONB
flexible columns carry the free-form business brain; fixed columns are what
every AI decision reads unconditionally. Additive, backward compatible.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b20000000003"
down_revision: Union[str, Sequence[str], None] = "b20000000002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> sa.JSON:
    """Mirror the model's JSONB-on-PostgreSQL / JSON-elsewhere variant."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create business_profiles."""
    op.create_table(
        "business_profiles",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("business_name", sa.String(255), nullable=False),
        sa.Column("industry", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("website", sa.String(2048), nullable=True),
        sa.Column("location", _jsonb(), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default=sa.text("'UTC'")),
        sa.Column("target_audience", _jsonb(), nullable=True),
        sa.Column("products_services", _jsonb(), nullable=True),
        sa.Column("usp", sa.Text(), nullable=True),
        sa.Column("brand_story", sa.Text(), nullable=True),
        sa.Column("brand_voice", _jsonb(), nullable=True),
        sa.Column("competitors", _jsonb(), nullable=True),
        sa.Column("marketing_goals", _jsonb(), nullable=True),
        sa.Column("business_hours", _jsonb(), nullable=True),
        sa.Column("contact_info", _jsonb(), nullable=True),
        sa.Column("logo_url", sa.String(2048), nullable=True),
        sa.Column("is_complete", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("organization_id", name="uq_business_profiles_org"),
    )
    op.create_index("ix_business_profiles_org", "business_profiles", ["organization_id"])
    op.create_index(
        "ix_business_profiles_created_by", "business_profiles", ["created_by_user_id"]
    )


def downgrade() -> None:
    """Drop business_profiles."""
    op.drop_index("ix_business_profiles_created_by", table_name="business_profiles")
    op.drop_index("ix_business_profiles_org", table_name="business_profiles")
    op.drop_table("business_profiles")
