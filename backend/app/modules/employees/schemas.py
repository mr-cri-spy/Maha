"""AI employee request/response schemas (employee + policy registries)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.constants import (
    EMPLOYEE_STATUSES,
    EMPLOYEE_TYPES,
    PERMISSION_TYPES,
    RISK_LEVELS,
)


class AIEmployeeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)  # model String(120)
    employee_type: str = Field(default="MARKETING")
    status: str = Field(default="DRAFT")
    autonomy_level: int = Field(default=2, ge=1, le=3)
    is_primary: bool = False
    system_instructions: str | None = None
    personality: dict[str, Any] | None = None
    working_hours: dict[str, Any] | None = None
    configuration: dict[str, Any] | None = None


class AIEmployeeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    employee_type: str | None = None
    status: str | None = None
    autonomy_level: int | None = Field(default=None, ge=1, le=3)
    is_primary: bool | None = None
    system_instructions: str | None = None
    personality: dict[str, Any] | None = None
    working_hours: dict[str, Any] | None = None
    configuration: dict[str, Any] | None = None


class AIEmployeeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    created_by_user_id: int | None
    name: str
    employee_type: str
    status: str
    autonomy_level: int
    is_primary: bool
    system_instructions: str | None
    personality: dict[str, Any] | None
    working_hours: dict[str, Any] | None
    configuration: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class EmployeeSkillCreate(BaseModel):
    skill_key: str = Field(min_length=1, max_length=60)
    skill_name: str | None = Field(default=None, max_length=120)
    enabled: bool = True
    config: dict[str, Any] | None = None


class EmployeeSkillUpdate(BaseModel):
    skill_key: str | None = Field(default=None, min_length=1, max_length=60)
    skill_name: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class EmployeeSkillRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    employee_id: int
    skill_key: str
    skill_name: str | None
    enabled: bool
    config: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class EmployeeToolCreate(BaseModel):
    tool_key: str = Field(min_length=1, max_length=60)
    tool_name: str | None = Field(default=None, max_length=120)
    enabled: bool = True
    risk_level: str = Field(default="MEDIUM")
    config: dict[str, Any] | None = None


class EmployeeToolUpdate(BaseModel):
    tool_key: str | None = Field(default=None, min_length=1, max_length=60)
    tool_name: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None
    risk_level: str | None = None
    config: dict[str, Any] | None = None


class EmployeeToolRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    employee_id: int
    tool_key: str
    tool_name: str | None
    enabled: bool
    risk_level: str
    config: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class EmployeePermissionCreate(BaseModel):
    permission_key: str = Field(min_length=1, max_length=120)
    permission_type: str = Field(default="APPROVAL")
    enabled: bool = True
    config: dict[str, Any] | None = None


class EmployeePermissionUpdate(BaseModel):
    permission_key: str | None = Field(default=None, min_length=1, max_length=120)
    permission_type: str | None = None
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class EmployeePermissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    employee_id: int
    permission_key: str
    permission_type: str
    enabled: bool
    config: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


# Runtime validation helpers shared with services (mirror DB CHECKs).
def ensure_employee_type(value: str) -> None:
    if value not in EMPLOYEE_TYPES:
        raise ValueError(f"employee_type must be one of {EMPLOYEE_TYPES}")


def ensure_employee_status(value: str) -> None:
    if value not in EMPLOYEE_STATUSES:
        raise ValueError(f"status must be one of {EMPLOYEE_STATUSES}")


def ensure_risk_level(value: str) -> None:
    if value not in RISK_LEVELS:
        raise ValueError(f"risk_level must be one of {RISK_LEVELS}")


def ensure_permission_type(value: str) -> None:
    if value not in PERMISSION_TYPES:
        raise ValueError(f"permission_type must be one of {PERMISSION_TYPES}")
