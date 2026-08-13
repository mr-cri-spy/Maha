"""AI employee + employee policy models (Backend Schema §7).

`ai_employees` is the engine identity/configuration row (Maya is the first
configuration, D-04/D-AUTONOMY). `employee_skills`, `employee_tools` and
`employee_permissions` are the backend-owned policy registries (EMP-02,
AGENT-07) that later phases turn into the Tool/Policy engines.

Cross-tenant integrity: children reference their employee through the composite
FK (organization_id, employee_id) -> ai_employees(organization_id, id), making
it impossible to attach a policy row to an employee of another organization at
the database level.
"""

from datetime import date
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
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
    EMPLOYEE_STATUSES,
    EMPLOYEE_TYPES,
    PERMISSION_TYPES,
    RISK_LEVELS,
)

_AUTONOMY = ", ".join(str(level) for level in (1, 2, 3))


def _enum_check(values: tuple[str, ...]) -> str:
    """Render a CHECK predicate string for a set of string constants."""
    return ", ".join(f"'{value}'" for value in values)


class AIEmployee(IntPkMixin, TimestampMixin, TenantMixin, CreatedByMixin, Base):
    """An AI employee (identity + engine configuration)."""

    __tablename__ = "ai_employees"
    __table_args__ = (
        # Composite unique key referenced by child policy rows (tenant-safe FK).
        UniqueConstraint("organization_id", "id", name="uq_ai_employees_org_id"),
        UniqueConstraint("organization_id", "name", name="uq_ai_employees_org_name"),
        Index("ix_ai_employees_org_status", "organization_id", "status"),
        # Exactly one primary employee (Maya) per organization.
        Index(
            "uq_ai_employees_primary_org",
            "organization_id",
            unique=True,
            postgresql_where=text("is_primary"),
            sqlite_where=text("is_primary"),
        ),
        CheckConstraint(
            f"employee_type IN ({_enum_check(EMPLOYEE_TYPES)})",
            name="chk_ai_employees_type",
        ),
        CheckConstraint(
            f"status IN ({_enum_check(EMPLOYEE_STATUSES)})", name="chk_ai_employees_status"
        ),
        CheckConstraint(f"autonomy_level IN ({_AUTONOMY})", name="chk_ai_employees_autonomy"),
        # Employee budget ledger >= 0 (mirrors b40000000002 migration).
        CheckConstraint("ai_daily_spent_usd >= 0", name="chk_ai_employees_ai_spent_ge_zero"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    employee_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="MARKETING", server_default=text("'MARKETING'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    # D-AUTONOMY: default to Level 2 (approval-gated) at onboarding.
    autonomy_level: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default=text("2")
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    system_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    personality: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    working_hours: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    configuration: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)

    # Employee daily AI budget ledger (review decision 1). The ceiling itself
    # lives in configuration.daily_budget_usd (backend-validated); these two
    # columns are the enforcement ledger for today's UTC day (cumulative spent +
    # the day tag), mirroring the org-level pattern. Optional: Phase 5+ can
    # revert to pure usage_records aggregation if per-employee concurrency is
    # ever a concern — the VALUES ARE DB TRUTH until then.
    ai_daily_spent_usd: Mapped[float] = mapped_column(
        Numeric(14, 8), nullable=False, default=0
    )
    ai_daily_spent_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class _EmployeePolicyMixin(TenantMixin, CreatedByMixin):
    """Shared tenant/actor columns for employee policy rows."""

    employee_id: Mapped[int] = mapped_column(Integer, nullable=False)


class EmployeeSkill(_EmployeePolicyMixin, IntPkMixin, TimestampMixin, Base):
    """A capability of an AI employee."""

    __tablename__ = "employee_skills"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_employee_skills_org_employee",
        ),
        UniqueConstraint(
            "organization_id",
            "employee_id",
            "skill_key",
            name="uq_employee_skills_org_emp_key",
        ),
    )

    skill_key: Mapped[str] = mapped_column(String(60), nullable=False)
    skill_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    config: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)


class EmployeeTool(_EmployeePolicyMixin, IntPkMixin, TimestampMixin, Base):
    """A tool an employee may use, with its risk classification (TOOL-04)."""

    __tablename__ = "employee_tools"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_employee_tools_org_employee",
        ),
        UniqueConstraint(
            "organization_id",
            "employee_id",
            "tool_key",
            name="uq_employee_tools_org_emp_key",
        ),
        CheckConstraint(
            f"risk_level IN ({_enum_check(RISK_LEVELS)})", name="chk_employee_tools_risk"
        ),
    )

    tool_key: Mapped[str] = mapped_column(String(60), nullable=False)
    tool_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    risk_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MEDIUM", server_default=text("'MEDIUM'")
    )
    config: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)


class EmployeePermission(_EmployeePolicyMixin, IntPkMixin, TimestampMixin, Base):
    """Backend-owned policy: what an employee may do and how it is gated."""

    __tablename__ = "employee_permissions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["ai_employees.organization_id", "ai_employees.id"],
            ondelete="CASCADE",
            name="fk_employee_permissions_org_employee",
        ),
        UniqueConstraint(
            "organization_id",
            "employee_id",
            "permission_key",
            name="uq_employee_permissions_org_emp_key",
        ),
        CheckConstraint(
            f"permission_type IN ({_enum_check(PERMISSION_TYPES)})",
            name="chk_employee_permissions_type",
        ),
    )

    permission_key: Mapped[str] = mapped_column(String(120), nullable=False)
    permission_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="APPROVAL", server_default=text("'APPROVAL'")
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    config: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
