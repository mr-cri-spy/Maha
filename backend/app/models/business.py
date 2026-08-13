"""Business profile model (Backend Schema §6) — the employee's business brain.

One active business profile per organization. All flexible business data is
stored as JSONB so later phases (knowledge, content, campaigns) can extend the
shape without schema churn; the fixed columns are the fields every AI decision
reads unconditionally.
"""

from typing import Any

from sqlalchemy import Boolean, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    CreatedByMixin,
    IntPkMixin,
    TenantMixin,
    TimestampMixin,
    jsonb_column,
)

DEFAULT_TIMEZONE = "UTC"


class BusinessProfile(IntPkMixin, TimestampMixin, TenantMixin, CreatedByMixin, Base):
    """The business's profile, feeding every AI employee decision."""

    __tablename__ = "business_profiles"
    __table_args__ = (
        # One active business profile per tenant.
        UniqueConstraint("organization_id", name="uq_business_profiles_org"),
        Index("ix_business_profiles_org", "organization_id"),
    )

    business_name: Mapped[str] = mapped_column(String(255), nullable=False)
    industry: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    website: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    location: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_TIMEZONE, server_default=text("'UTC'")
    )
    target_audience: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    products_services: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    usp: Mapped[str | None] = mapped_column(Text, nullable=True)
    brand_story: Mapped[str | None] = mapped_column(Text, nullable=True)
    brand_voice: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    competitors: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    marketing_goals: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    business_hours: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    contact_info: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    is_complete: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
