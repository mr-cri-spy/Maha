"""ORM models package.

Importing this package registers every model on `Base.metadata` so Alembic
autogenerate sees the full schema.
"""

from app.models.base import (
    Base,
    CreatedByMixin,
    IntPkMixin,
    TenantMixin,
    TimestampMixin,
    jsonb_column,
)
from app.models.business import BusinessProfile
from app.models.employee import (
    AIEmployee,
    EmployeePermission,
    EmployeeSkill,
    EmployeeTool,
)
from app.models.goal import Goal
from app.models.identity import AuditLog, Organization, OrganizationMember, User
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeSource
from app.models.tasks import Plan, Task, TaskRun, TaskStep
from app.models.usage import UsageRecord

__all__ = [
    "AIEmployee",
    "AuditLog",
    "Base",
    "BusinessProfile",
    "CreatedByMixin",
    "EmployeePermission",
    "EmployeeSkill",
    "EmployeeTool",
    "Goal",
    "IntPkMixin",
    "KnowledgeChunk",
    "KnowledgeDocument",
    "KnowledgeSource",
    "Organization",
    "OrganizationMember",
    "Plan",
    "TenantMixin",
    "Task",
    "TaskRun",
    "TaskStep",
    "TimestampMixin",
    "UsageRecord",
    "User",
    "jsonb_column",
]
