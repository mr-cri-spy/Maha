"""Usage recorder (plan §4.22, O-P4-USAGE / O-P3-USAGE, AI-03).

Captures one `usage_records` row per AI operation. Always records — even when
the provider call fails — so no spend is ever silently un-metered, and a
metering failure must never grant free execution (it raises). This module
depends only on the model + session: no provider, no policy, no gateway.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.constants import USAGE_STATUSES
from app.models.usage import UsageRecord
from app.modules.ai import errors
from app.modules.ai.providers.base import ProviderUsage
from config.logging import get_logger

logger = get_logger(__name__)


class UsageRecorder:
    """Creates and persists `usage_records` rows."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def record(
        self,
        *,
        organization_id: int,
        employee_id: int | None,
        user_id: int | None,
        provider: str,
        model: str,
        operation: str,
        usage: ProviderUsage,
        status: str,
        error_code: str | None = None,
        request_id: str,
        estimated_cost_usd: Decimal | None = None,
        data_sent_summary: dict[str, Any] | None = None,
    ) -> UsageRecord:
        """Persist a metering row; raise if status is not a known status."""
        if status not in USAGE_STATUSES:
            raise errors.AIUsageError(f"Unknown usage status: {status}")
        row = UsageRecord(
            organization_id=organization_id,
            ai_employee_id=employee_id,
            user_id=user_id,
            provider=provider,
            model=model,
            operation=operation,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            total_tokens=usage.total_tokens,
            latency_ms=usage.latency_ms,
            estimated_cost_usd=estimated_cost_usd or Decimal("0"),
            request_id=request_id,
            status=status,
            error_code=error_code,
            data_sent_summary=data_sent_summary,
        )
        self._db.add(row)
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            logger.exception(
                "ai.usage.record_failed",
                extra={
                    "organization_id": organization_id,
                    "provider": provider,
                    "model": model,
                    "operation": operation,
                },
            )
            # A metering failure must not silently allow unbounded execution.
            raise errors.AIUsageError(
                "Could not record AI usage", code="AI_USAGE_WRITE_FAILED"
            ) from None
        return row


__all__ = ["UsageRecorder"]
