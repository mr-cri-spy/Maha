"""AI configuration service: projects an employee's `configuration` JSONB into
an effective `AIEmployeeConfig` (plan §4.5). Validates provider/model on read
so a misconfigured employee fails fast before the runtime does any I/O.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.employee import AIEmployee
from app.modules.ai import errors
from app.modules.ai.employee_config import AIEmployeeConfig


class AIConfigService:
    """Reads and validates an employee's effective AI configuration."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def effective_config(
        self, *, organization_id: int, employee_id: int
    ) -> AIEmployeeConfig:
        """Return the validated effective config for an employee (404 if absent)."""
        employee = (
            self._db.query(AIEmployee)
            .filter(
                AIEmployee.organization_id == organization_id,
                AIEmployee.id == employee_id,
            )
            .one_or_none()
        )
        if employee is None:
            raise errors.AIValidationError("Employee not found", code="AI_EMPLOYEE_NOT_FOUND")
        return AIEmployeeConfig.from_employee(employee)


__all__ = ["AIConfigService"]
