"""Task Engine API + planner schemas (Phase 5, §9).

`StructuredPlan` (and its children) is the VALIDATED shape the planner's
structured output must match before it can be persisted to `plans.plan_json`.
Every bound here is backend-owned: task/step counts, allowed `action_type`s,
priority values, and `depends_on` bounds (D-PH5-DEPS, D-PH5-DEPTH). A
malformed/overreaching model output fails validation and is recorded as a
generation failure — it is never persisted and never auto-executed (§5 gate 2).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.constants import (
    ACTION_TYPES,
    MAX_DEPENDS_ON,
    MAX_STEPS_PER_TASK,
    MAX_TASKS_PER_PLAN,
    TASK_PRIORITIES,
    TASK_TYPES,
)


# --- planner structured output (validated, bounded) --------------------------
class StructuredStep(BaseModel):
    """One executable step inside a structured task."""

    position: int = Field(ge=1)
    action_type: str
    input: dict[str, Any] = Field(default_factory=dict)

    @field_validator("action_type")
    @classmethod
    def _action_known(cls, value: str) -> str:
        if value not in ACTION_TYPES:
            raise ValueError(f"action_type must be one of {ACTION_TYPES}")
        return value

    @field_validator("input")
    @classmethod
    def _input_bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(value) > 20:
            raise ValueError("step input has too many fields")
        for key, entry in value.items():
            if isinstance(entry, str) and len(entry) > 8_000:
                raise ValueError(f"step input field '{key}' is too long")
        return value


class StructuredTask(BaseModel):
    """A task the planner proposes for a goal."""

    position: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2_000)
    task_type: str = Field(default="GENERATION")
    priority: str = Field(default="MEDIUM")
    depends_on: list[int] = Field(default_factory=list)
    steps: list[StructuredStep] = Field(min_length=1, max_length=MAX_STEPS_PER_TASK)

    @field_validator("task_type")
    @classmethod
    def _type_known(cls, value: str) -> str:
        if value not in TASK_TYPES:
            raise ValueError(f"task_type must be one of {TASK_TYPES}")
        return value

    @field_validator("priority")
    @classmethod
    def _priority_known(cls, value: str) -> str:
        if value not in TASK_PRIORITIES:
            raise ValueError(f"priority must be one of {TASK_PRIORITIES}")
        return value

    @field_validator("depends_on")
    @classmethod
    def _depends_on_bounded(cls, value: list[int]) -> list[int]:
        if len(value) > MAX_DEPENDS_ON:
            raise ValueError(f"depends_on exceeds {MAX_DEPENDS_ON} entries")
        if len(set(value)) != len(value):
            raise ValueError("depends_on contains duplicates")
        for task_id in value:
            if task_id <= 0:
                raise ValueError("depends_on entries must be positive task ids")
        return value

    @model_validator(mode="after")
    def _step_positions_unique(self) -> StructuredTask:
        positions = [s.position for s in self.steps]
        if len(positions) != len(set(positions)):
            raise ValueError("task steps must have unique positions")
        return self


class StructuredPlan(BaseModel):
    """The complete validated planner artifact for one goal."""

    title: str = Field(min_length=1, max_length=255)
    summary: str | None = Field(default=None, max_length=4_000)
    tasks: list[StructuredTask] = Field(min_length=1, max_length=MAX_TASKS_PER_PLAN)

    @model_validator(mode="after")
    def _task_positions_unique(self) -> StructuredPlan:
        positions = [t.position for t in self.tasks]
        if len(positions) != len(set(positions)):
            raise ValueError("plan tasks must have unique positions")
        return self


# --- API response shapes -----------------------------------------------------
class PlanGenerateResult(BaseModel):
    plan_id: int
    generation_status: str


class PlanStartResult(BaseModel):
    run_ids: list[int]


class TaskQueueResult(BaseModel):
    run_id: int


class PlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    created_by_user_id: int | None
    goal_id: int | None
    employee_id: int | None
    title: str
    status: str
    summary: str | None
    plan_json: dict[str, Any] | None
    version: int
    generation_status: str
    generation_error: dict[str, Any] | None
    generated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class StepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    task_id: int
    position: int
    action_type: str
    input_json: dict[str, Any]
    status: str
    result_json: dict[str, Any] | None
    error_code: str | None
    started_at: datetime | None
    finished_at: datetime | None
    approval_required: bool
    approval_requested_at: datetime | None
    approval_decision: str | None
    approved_by_user_id: int | None
    approval_decided_at: datetime | None
    execution_deferred: bool


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    task_id: int
    run_number: int
    status: str
    trigger: str
    provider: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: int
    estimated_cost_usd: Decimal
    request_id: str | None
    error_code: str | None
    started_at: datetime | None
    finished_at: datetime | None
    claimed_at: datetime | None
    claimed_by: str | None
    created_at: datetime
    updated_at: datetime


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    created_by_user_id: int | None
    goal_id: int | None
    plan_id: int | None
    employee_id: int | None
    title: str
    description: str | None
    task_type: str
    priority: str
    status: str
    depends_on: list[Any] | None
    position: int
    due_date: datetime | None
    created_at: datetime
    updated_at: datetime


class TaskDetailRead(TaskRead):
    steps: list[StepRead] = Field(default_factory=list)
    latest_run: RunRead | None = None


class TimelineEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_type: str
    resource_type: str | None
    resource_id: str | None
    user_id: int | None
    outcome: str
    details: str | None
    created_at: datetime


__all__ = [
    "PlanGenerateResult",
    "PlanRead",
    "PlanStartResult",
    "RunRead",
    "StepRead",
    "StructuredPlan",
    "StructuredStep",
    "StructuredTask",
    "TaskDetailRead",
    "TaskQueueResult",
    "TaskRead",
    "TimelineEventRead",
]
