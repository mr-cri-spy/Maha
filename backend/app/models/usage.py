"""AI usage metering model (Backend Schema §18; ANA-05, TR-02, AI-03).

`usage_records` is the canonical per-call meter for AI operations. It records
every provider request (success or failure-with-code) with tokens, latency,
estimated cost, and a data-sent summary for the privacy audit trail (MCP Sec
§19). It is NOT a billing system: billing/subscriptions stay deferred to
Phase 18. Pulled forward into Phase 4 per the approved plan (O-P3-USAGE).

Created with a BIGINT primary key (O-P3-BIGINT): this is a high-volume table.
Tenant isolation follows the established org-scoped pattern; the optional
employee binding uses the composite-FK convention so a record can only ever
reference an employee of the SAME organization.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    BigIntPkMixin,
    TimestampMixin,
    jsonb_column,
    utcnow,
)
from app.models.constants import USAGE_STATUSES


def _enum_check(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class UsageRecord(BigIntPkMixin, TimestampMixin, Base):
    """A single AI operation's metering row."""

    __tablename__ = "usage_records"
    __table_args__ = (
        # employee_id optional; when set it must be an employee of THIS org
        # (tuple FK, MATCH SIMPLE: NULL passes).
        ForeignKeyConstraint(
            ["organization_id", "ai_employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_usage_records_org_employee",
        ),
        CheckConstraint(
            f"status IN ({_enum_check(USAGE_STATUSES)})", name="chk_usage_records_status"
        ),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND total_tokens >= 0",
            name="chk_usage_records_tokens_ge_zero",
        ),
        CheckConstraint(
            "latency_ms >= 0 AND estimated_cost_usd >= 0",
            name="chk_usage_records_cost_latency_ge_zero",
        ),
        Index("ix_usage_records_org_created", "organization_id", "created_at"),
        Index(
            "ix_usage_records_org_employee_created",
            "organization_id",
            "ai_employee_id",
            "created_at",
        ),
        Index("ix_usage_records_request_id", "request_id"),
    )

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ai_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    operation: Mapped[str] = mapped_column(String(40), nullable=False)
    # Where available (provider-reported); default 0 when unknown on failure.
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
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="ok", server_default=text("'ok'")
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data_sent_summary: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    @property
    def cost_usd_float(self) -> float:
        """Estimated cost as a plain float (for analytics/API responses)."""
        return float(self.estimated_cost_usd)


# Silence unused re-export linters when only the class is consumed elsewhere.
__all__ = ["UsageRecord", "USAGE_STATUSES"]
