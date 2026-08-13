"""Shared ORM declarative base and mixins."""

from datetime import UTC, datetime

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from config.database import Base


def utcnow() -> datetime:
    """Timezone-aware UTC now for default timestamps."""
    return datetime.now(UTC)


def jsonb_column() -> JSON:
    """Flexible-config column: JSONB on PostgreSQL, JSON elsewhere.

    SQLite (fast unit tests) stores the same payload as JSON text, keeping the
    column portable while production gets real `jsonb` (queryable, GIN-ready).
    """
    return JSON().with_variant(JSONB, "postgresql")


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


class BigIntPkMixin:
    """Adds a BIGINT primary key for high-volume tables (O-P3-BIGINT).

    SQLite (unit tests) uses INTEGER so its autoincrement works; PostgreSQL
    keeps a real BIGSERIAL-backed bigint.
    """

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )


class TenantMixin:
    """Marks an entity as organization-owned (Settings §14, Master §8).

    Every tenant-owned table carries `organization_id NOT NULL` with a cascade
    FK to `organizations.id`. Within an organization, identity is derived from
    the DB only (D-AUTH); the value is always supplied by the repository /
    request context, never trusted from the client.
    """

    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )


class CreatedByMixin:
    """Tracks the user who created a row (FK SET NULL keeps data on user loss)."""

    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )


# Re-exported for copy convenience (imports are linted per-file).
__all__ = [
    "Base",
    "BigIntPkMixin",
    "CreatedByMixin",
    "IntPkMixin",
    "TenantMixin",
    "TimestampMixin",
    "jsonb_column",
    "utcnow",
]
