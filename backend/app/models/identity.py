"""ORM models for identity and organizations (Phase 2 auth foundation).

Covers Backend Schema §5 (users, organizations, organization_members) and the
audit log. Supabase Auth is the source of identity; a user row is created
lazily the first time a valid Supabase session is seen. Authorization (roles,
membership, tenant isolation) is owned by THIS schema, never by the client.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IntPkMixin, TimestampMixin, utcnow


class User(IntPkMixin, TimestampMixin, Base):
    """A person who signs in via Supabase Auth."""

    __tablename__ = "users"

    # Supabase `sub` claim — stable external identity.
    auth_subject: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    memberships: Mapped[list["OrganizationMember"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Organization(IntPkMixin, TimestampMixin, Base):
    """A tenant. All tenant-owned data hangs off an organization."""

    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)

    members: Mapped[list["OrganizationMember"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )


class OrganizationMember(IntPkMixin, TimestampMixin, Base):
    """Membership + role of a user in an organization (RBAC source of truth)."""

    __tablename__ = "organization_members"
    __table_args__ = (
        # A user can only appear once per organization.
        UniqueConstraint("organization_id", "user_id", name="uq_org_member"),
        # DB-level guard that mirrors the service-level role validation (D-AUTH).
        CheckConstraint(
            "role IN ('OWNER', 'ADMIN', 'MANAGER', 'MEMBER', 'VIEWER')",
            name="chk_org_members_role",
        ),
        Index("ix_org_members_user", "user_id"),
        Index("ix_org_members_org", "organization_id"),
    )

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # One of: OWNER, ADMIN, MANAGER, MEMBER, VIEWER (D-AUTH).
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="MEMBER")

    organization: Mapped[Organization] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")


class AuditLog(IntPkMixin, Base):
    """Security/authorization audit events (D-AUTH). Append-only paper trail."""

    __tablename__ = "audit_logs"

    organization_id: Mapped[int] = mapped_column(
        Integer, index=True, nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    actor_auth_subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False, default="success")
    resource_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    __table_args__ = (Index("ix_audit_org_event", "organization_id", "event_type"),)
