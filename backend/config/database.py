"""Database engine, session factory, and declarative base.

PostgreSQL is the primary database; pgvector is used for knowledge embeddings
and semantic retrieval (Backend Schema §2). Every tenant-owned entity must
carry an `organization_id` (Settings §14) — enforced at model level in later
phases; the org-scoped query helper lives here.
"""

from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Query, Session, sessionmaker

from config.settings import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def build_engine_url() -> str:
    return get_settings().database_url


def create_db_engine() -> Engine:
    """Create the SQLAlchemy engine from settings."""
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.database_connect_timeout},
    )


engine = create_db_engine()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def scope_query(query: Query, org_id: int) -> Query:
    """Attach the mandatory tenant filter to a query.

    Later phases will build typed base repositories that guarantee this on
    every tenant-owned entity (Tenant isolation is mandatory — Master §8).
    """
    return query.filter_by(organization_id=org_id)
