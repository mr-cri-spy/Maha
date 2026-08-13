"""Shared ORM declarative base and mixins."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer
from sqlalchemy.orm import Mapped, mapped_column

from config.database import Base


def utcnow() -> datetime:
    """Timezone-aware UTC now for default timestamps."""
    return datetime.now(UTC)


class TimestampMixin:
    """Adds created_at / updated_at columns and keeps updated_at current."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class IntPkMixin:
    """Adds an auto-increment integer primary key."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)


class TenantMixin:
    """Marks an entity as organization-owned.

    Every tenant-owned table carries `organization_id` (Settings §14) and
    queries must always scope by it (Master §8).
    """

    organization_id: Mapped[int] = mapped_column(
        Integer, index=True, nullable=False
    )


__all__ = ["Base", "IntPkMixin", "TenantMixin", "TimestampMixin", "utcnow"]
