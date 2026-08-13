"""Business profile request/response schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BusinessProfileCreate(BaseModel):
    business_name: str = Field(min_length=1, max_length=255)
    industry: str = Field(min_length=1, max_length=120)
    description: str | None = None
    website: str | None = Field(default=None, max_length=2048)
    location: dict[str, Any] | None = None
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    target_audience: dict[str, Any] | None = None
    products_services: dict[str, Any] | None = None
    usp: str | None = None
    brand_story: str | None = None
    brand_voice: dict[str, Any] | None = None
    competitors: dict[str, Any] | None = None
    marketing_goals: dict[str, Any] | None = None
    business_hours: dict[str, Any] | None = None
    contact_info: dict[str, Any] | None = None
    logo_url: str | None = Field(default=None, max_length=2048)
    is_complete: bool = False


class BusinessProfileUpdate(BaseModel):
    business_name: str | None = Field(default=None, min_length=1, max_length=255)
    industry: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    website: str | None = Field(default=None, max_length=2048)
    location: dict[str, Any] | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    target_audience: dict[str, Any] | None = None
    products_services: dict[str, Any] | None = None
    usp: str | None = None
    brand_story: str | None = None
    brand_voice: dict[str, Any] | None = None
    competitors: dict[str, Any] | None = None
    marketing_goals: dict[str, Any] | None = None
    business_hours: dict[str, Any] | None = None
    contact_info: dict[str, Any] | None = None
    logo_url: str | None = Field(default=None, max_length=2048)
    is_complete: bool | None = None


class BusinessProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    created_by_user_id: int | None
    business_name: str
    industry: str
    description: str | None
    website: str | None
    location: dict[str, Any] | None
    timezone: str
    target_audience: dict[str, Any] | None
    products_services: dict[str, Any] | None
    usp: str | None
    brand_story: str | None
    brand_voice: dict[str, Any] | None
    competitors: dict[str, Any] | None
    marketing_goals: dict[str, Any] | None
    business_hours: dict[str, Any] | None
    contact_info: dict[str, Any] | None
    logo_url: str | None
    is_complete: bool
    created_at: datetime
    updated_at: datetime
