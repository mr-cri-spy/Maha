"""Organization and membership request/response schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.roles import ALL_ROLES, is_valid_role


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(
        default=None,
        max_length=120,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    slug: str | None = Field(
        default=None,
        max_length=120,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )


class OrganizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    created_at: datetime


class MembershipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organization_id: int
    user_id: int
    role: str


class MemberAdd(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: str = "MEMBER"

    @field_validator("role")
    @classmethod
    def _valid_role(cls, value: str) -> str:
        if not is_valid_role(value):
            raise ValueError(f"Invalid role; expected one of {sorted(ALL_ROLES)}")
        return value


class MemberUpdate(BaseModel):
    role: str

    @field_validator("role")
    @classmethod
    def _valid_role(cls, value: str) -> str:
        if not is_valid_role(value):
            raise ValueError(f"Invalid role; expected one of {sorted(ALL_ROLES)}")
        return value


class MemberRead(BaseModel):
    user_id: int
    email: str
    full_name: str | None
    role: str
