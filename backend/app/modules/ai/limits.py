"""Limits engine (plan §4.19, O-P4-BUDGET, D-LIMITS; review decisions 1 & 2).

Enforces the two distinct backend-enforced daily AI budgets — the organization-
wide aggregate ceiling (hard upper bound across ALL employees) and the per-
employee ceiling — plus the per-run controls the MODEL cannot override (max
tool calls/run, max retries, max timeout, max tokens/run).

Concurrency (review decision 1): budget admission is an ATOMIC conditional
UPDATE against the reservation ledger column on the organization (and employee)
row: `SET spent = spent + :cost WHERE committed + spent + :cost <= ceiling`.
The row lock + WHERE re-evaluation means two concurrent requests cannot both
over-spend the org ceiling — the second simply blocks on the row lock and then
sees the reservation already made. No check-then-act race exists.

Status semantics (review decision 2):
- A provider call that completes successfully records status='ok'.
- A provider call that reaches the provider but fails records status='failed'.
- A PRE-FLIGHT denial (budget/status/policy gate) happens BEFORE any provider
  I/O: it writes NO usage record and is instead audited as AI_BUDGET_STOPPED /
  AI_STATUS_BLOCKED / AI_POLICY_DENIED.
- status='budget' means an operation was actually STOPPED by a budget
  enforcement point mid-flight. Phase 4 has no such mid-flight path (all budget
  gates are pre-flight), so no Phase 4 code path writes it; the value remains a
  reserved state for streaming/execution in later phases.
- A successful provider response is NEVER relabeled 'budget' simply because the
  resulting cumulative daily usage crossed a threshold.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.models.employee import AIEmployee
from app.models.identity import Organization
from app.models.usage import UsageRecord
from app.modules.ai import errors
from app.modules.ai.employee_config import AIEmployeeConfig

_USAGE_STATUSES_FOR_SPEND = ("ok", "failed", "blocked", "denied", "budget")


def _utc_today() -> date:
    return datetime.now(UTC).date()


def _utc_today_start() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


class LimitsEngine:
    """Pure enforcement logic; raises typed errors on any breach.

    All thresholds come from backend-owned truth: the org ceiling lives on the
    `organizations` row, the per-employee ceiling in the validated configuration
    JSONB, and the cumulative spend is read from `usage_records` (canonical
    meter) + the atomic reservation ledger. Nothing is trusted from the client.
    """

    def __init__(self, db: Session) -> None:
        self._db = db

    # --- committed spend (DB truth: canonical meter) -------------------------
    def _committed_since(
        self,
        *,
        organization_id: int,
        employee_id: int | None,
        since: datetime,
    ) -> Decimal:
        stmt = (
            select(func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0))
            .where(
                UsageRecord.organization_id == organization_id,
                UsageRecord.created_at >= since,
            )
        )
        if employee_id is not None:
            stmt = stmt.where(UsageRecord.ai_employee_id == employee_id)
        value = self._db.scalar(stmt)
        return Decimal(value or 0)

    def _committed_org_today(self, organization_id: int) -> Decimal:
        return self._committed_since(
            organization_id=organization_id, employee_id=None, since=_utc_today_start()
        )

    def _committed_employee_today(
        self, organization_id: int, employee_id: int
    ) -> Decimal:
        return self._committed_since(
            organization_id=organization_id,
            employee_id=employee_id,
            since=_utc_today_start(),
        )

    def _org_budget(self, organization_id: int) -> Decimal:
        value = self._db.scalar(
            select(Organization.ai_daily_budget_usd).where(
                Organization.id == organization_id
            )
        )
        return Decimal(value if value is not None else 0)

    # --- atomic reservation against the ledger -------------------------------
    def _reserve_org(self, organization_id: int, amount: Decimal) -> bool:
        today = _utc_today()
        committed = select(func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0)).where(
            UsageRecord.organization_id == organization_id,
            UsageRecord.created_at >= _utc_today_start(),
        ).scalar_subquery()
        rollover = or_(
            Organization.ai_daily_spent_date.is_(None),
            Organization.ai_daily_spent_date != today,
        )
        new_spent = case((rollover, amount), else_=Organization.ai_daily_spent_usd + amount)
        new_projection = case(
            (rollover, committed + amount),
            else_=committed + Organization.ai_daily_spent_usd + amount,
        )
        stmt = (
            update(Organization)
            .where(
                Organization.id == organization_id,
                new_projection <= Organization.ai_daily_budget_usd,
            )
            .values(ai_daily_spent_date=today, ai_daily_spent_usd=new_spent)
        )
        result = self._db.execute(stmt)
        return (cast("CursorResult[Any]", result).rowcount or 0) == 1

    def _reserve_employee(
        self, organization_id: int, employee_id: int, amount: Decimal, budget: Decimal
    ) -> bool:
        today = _utc_today()
        committed = select(func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0)).where(
            UsageRecord.organization_id == organization_id,
            UsageRecord.ai_employee_id == employee_id,
            UsageRecord.created_at >= _utc_today_start(),
        ).scalar_subquery()
        rollover = or_(
            AIEmployee.ai_daily_spent_date.is_(None),
            AIEmployee.ai_daily_spent_date != today,
        )
        new_spent = case((rollover, amount), else_=AIEmployee.ai_daily_spent_usd + amount)
        new_projection = case(
            (rollover, committed + amount),
            else_=committed + AIEmployee.ai_daily_spent_usd + amount,
        )
        stmt = (
            update(AIEmployee)
            .where(
                AIEmployee.organization_id == organization_id,
                AIEmployee.id == employee_id,
                new_projection <= budget,
            )
            .values(ai_daily_spent_date=today, ai_daily_spent_usd=new_spent)
        )
        result = self._db.execute(stmt)
        return (cast("CursorResult[Any]", result).rowcount or 0) == 1

    def preflight(
        self,
        config: AIEmployeeConfig,
        *,
        organization_id: int,
        employee_id: int | None,
        estimated_cost_usd: Decimal,
    ) -> None:
        """Reserve budget before any provider I/O (hard-stop; atomic).

        Raises `AIBudgetExceededError` on any breach. NO usage record is written
        for a denial here — the caller audits AI_BUDGET_STOPPED instead
        (review decision 2).
        """
        amount = Decimal(str(estimated_cost_usd))
        if amount < 0:
            raise errors.AIValidationError("estimated_cost_usd must be >= 0")

        if config.max_tokens_per_run <= 0:
            raise errors.AIBudgetExceededError(
                "Token allowance disabled for this employee", code="AI_TOKENS_DISABLED"
            )

        org_budget = self._org_budget(organization_id)
        if org_budget <= 0:
            raise errors.AIBudgetExceededError(
                "Daily AI budget is disabled for this organization",
                code="AI_BUDGET_DISABLED",
            )
        if not self._reserve_org(organization_id, amount):
            spend = self._committed_org_today(organization_id)
            raise errors.AIBudgetExceededError(
                f"Daily org AI budget exhausted ({spend:.4f} committed)",
                code="AI_BUDGET_EXCEEDED",
            )

        if employee_id is not None:
            if config.daily_budget_usd <= 0:
                # Roll back the org reservation before surfacing the error.
                self._db.rollback()
                raise errors.AIBudgetExceededError(
                    "Daily employee AI budget is disabled",
                    code="AI_BUDGET_DISABLED",
                )
            reserved = self._reserve_employee(
                organization_id,
                employee_id,
                amount,
                Decimal(str(config.daily_budget_usd)),
            )
            if not reserved:
                self._db.rollback()
                raise errors.AIBudgetExceededError(
                    "Daily employee AI budget exhausted",
                    code="AI_BUDGET_EXCEEDED",
                )

    def settle(self, *, organization_id: int, employee_id: int | None, amount: Decimal) -> None:
        """Release an unused pre-flight reservation after the op settles.

        The actual cost is already durable in `usage_records` (the canonical
        meter); this only unwinds the reservation so the ledger reflects
        committed spend only. Booking stays accurate regardless of success or
        failure of the provider call.
        """
        today = _utc_today()

        def _release_org() -> None:
            new_spent = case(
                (Organization.ai_daily_spent_usd - amount < 0, Decimal("0")),
                else_=Organization.ai_daily_spent_usd - amount,
            )
            self._db.execute(
                update(Organization)
                .where(
                    Organization.id == organization_id,
                    Organization.ai_daily_spent_date == today,
                )
                .values(ai_daily_spent_usd=new_spent)
            )

        def _release_employee() -> None:
            new_spent = case(
                (AIEmployee.ai_daily_spent_usd - amount < 0, Decimal("0")),
                else_=AIEmployee.ai_daily_spent_usd - amount,
            )
            self._db.execute(
                update(AIEmployee)
                .where(
                    AIEmployee.organization_id == organization_id,
                    AIEmployee.id == employee_id,
                    AIEmployee.ai_daily_spent_date == today,
                )
                .values(ai_daily_spent_usd=new_spent)
            )

        _release_org()
        if employee_id is not None:
            _release_employee()

    @staticmethod
    def assert_under_run_token_budget(
        config: AIEmployeeConfig, *, estimated_input_tokens: int, output_tokens: int
    ) -> None:
        """Reject a request whose projected run size exceeds the run budget."""
        projected = estimated_input_tokens + output_tokens
        if projected > config.max_tokens_per_run:
            raise errors.AIBudgetExceededError(
                f"Run token budget exceeded ({projected} > {config.max_tokens_per_run})",
                code="AI_TOKEN_BUDGET_EXCEEDED",
            )


__all__ = ["LimitsEngine"]
