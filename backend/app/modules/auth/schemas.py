"""Auth request/response schemas (identity & org switching)."""

from pydantic import BaseModel, ConfigDict

from app.modules.organizations.schemas import OrganizationRead


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str | None


class OrganizationMembershipRead(BaseModel):
    organization: OrganizationRead
    role: str
