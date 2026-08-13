"""Goal model (Backend Schema §8; FLOW-02) — anchor of the core loop.

`goals` belongs to the business/employee execution layer: organization-scoped
and optionally bound to an `ai_employee` (composite FK guarantees the employee
belongs to the same organization). The model is intentionally extensible for
the future task/plan relationship (Phase 8 `tasks` hang off goals) without
pulling execution tables forward.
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
    Numeric,
    String,
    Text,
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
    GOAL_PRIORITIES,
    GOAL_SOURCES,
    GOAL_STATUSES,
)


def _enum_check(values: tuple[str, ...]) -> str:
    """Render a CHECK predicate string for a set of string constants."""
    return ", ".join(f"'{value}'" for value in values)


class Goal(IntPkMixin, TimestampMixin, TenantMixin, CreatedByMixin, Base):
    """A business objective whose progress the AI employee drives."""

    __tablename__ = "goals"
    __table_args__ = (
        # employee_id may be NULL (org-level goal); when set it must reference an
        # employee of THIS organization (tuple FK, MATCH SIMPLE: NULL passes).
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_goals_org_employee",
        ),
        Index("ix_goals_org_status", "organization_id", "status"),
        Index("ix_goals_org_employee", "organization_id", "employee_id"),
        Index("ix_goals_org_priority", "organization_id", "priority"),
        Index("ix_goals_org_deadline", "organization_id", "deadline"),
        CheckConstraint(
            f"priority IN ({_enum_check(GOAL_PRIORITIES)})", name="chk_goals_priority"
        ),
        CheckConstraint(f"status IN ({_enum_check(GOAL_STATUSES)})", name="chk_goals_status"),
        CheckConstraint(f"source IN ({_enum_check(GOAL_SOURCES)})", name="chk_goals_source"),
        CheckConstraint(
            "target_value IS NULL OR target_value >= 0", name="chk_goals_target_ge_zero"
        ),
    )

    employee_id: Mapped[int] = mapped_column(
        ForeignKey("ai_employees.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    objective_type: Mapped[str] = mapped_column(String(80), nullable=False)
    target_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    current_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MEDIUM", server_default=text("'MEDIUM'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MANUAL", server_default=text("'MANUAL'")
    )
    milestones: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
