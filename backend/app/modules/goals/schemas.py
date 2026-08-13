"""Goal request/response schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.constants import GOAL_PRIORITIES, GOAL_SOURCES, GOAL_STATUSES


class GoalCreate(BaseModel):
    employee_id: int | None = None
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    objective_type: str = Field(min_length=1, max_length=80)
    target_value: Decimal | None = Field(default=None, ge=0)
    current_value: Decimal | None = None
    unit: str | None = Field(default=None, max_length=40)
    priority: str = Field(default="MEDIUM")
    status: str = Field(default="DRAFT")
    deadline: datetime | None = None
    source: str = Field(default="MANUAL")
    milestones: dict[str, Any] | None = None


class GoalUpdate(BaseModel):
    employee_id: int | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    objective_type: str | None = Field(default=None, min_length=1, max_length=80)
    target_value: Decimal | None = Field(default=None, ge=0)
    current_value: Decimal | None = None
    unit: str | None = Field(default=None, max_length=40)
    priority: str | None = None
    status: str | None = None
    deadline: datetime | None = None
    source: str | None = None
    milestones: dict[str, Any] | None = None


class GoalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    created_by_user_id: int | None
    employee_id: int | None
    title: str
    description: str | None
    objective_type: str
    target_value: Decimal | None
    current_value: Decimal | None
    unit: str | None
    priority: str
    status: str
    deadline: datetime | None
    source: str
    milestones: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


# Runtime validation helpers (mirror DB CHECKs).
def ensure_goal_priority(value: str) -> None:
    if value not in GOAL_PRIORITIES:
        raise ValueError(f"priority must be one of {GOAL_PRIORITIES}")


def ensure_goal_status(value: str) -> None:
    if value not in GOAL_STATUSES:
        raise ValueError(f"status must be one of {GOAL_STATUSES}")


def ensure_goal_source(value: str) -> None:
    if value not in GOAL_SOURCES:
        raise ValueError(f"source must be one of {GOAL_SOURCES}")
