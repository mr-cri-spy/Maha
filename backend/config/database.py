"""Database engine, session factory, and declarative base.

PostgreSQL is the primary database; pgvector is used for knowledge embeddings
and semantic retrieval (Backend Schema §2). Every tenant-owned entity must
carry an `organization_id` (Settings §14) — enforced at model level in later
phases; the org-scoped query helper lives here.

The engine and session factory are created lazily so tests can point the app
at a throwaway SQLite database without touching Postgres (no local PG/Redis
on dev machines). Call `reset_engine()` before swapping the database URL.
"""

from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Query, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from config.settings import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def build_engine_url() -> str:
    return get_settings().database_url


def create_db_engine() -> Engine:
    """Create the SQLAlchemy engine from settings.

    SQLite (tests / local scratch) uses a shared in-memory pool so every
    session observes the same data; pool size options are Postgres-only.
    """
    settings = get_settings()
    is_sqlite = settings.database_url.startswith("sqlite")
    connect_args: dict = {}
    kwargs: dict = {"pool_pre_ping": True}
    if is_sqlite:
        # Sync FastAPI dependencies run in a threadpool; the in-memory
        # database must be shareable across those threads.
        connect_args = {"check_same_thread": False}
        if ":memory:" in settings.database_url:
            kwargs["poolclass"] = StaticPool
    else:
        connect_args = {"connect_timeout": settings.database_connect_timeout}
        kwargs["pool_size"] = settings.database_pool_size
        kwargs["max_overflow"] = settings.database_max_overflow

    return create_engine(settings.database_url, connect_args=connect_args, **kwargs)


_engine: Engine | None = None
_session_factory: sessionmaker | None = None


def get_engine() -> Engine:
    """Return the lazily-created application engine."""
    global _engine
    if _engine is None:
        _engine = create_db_engine()
    return _engine


def get_session_factory() -> sessionmaker:
    """Return the lazily-created session factory bound to the app engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(), autoflush=False, autocommit=False
        )
    return _session_factory


def reset_engine() -> None:
    """Drop cached engine/session state (tests swap the database this way)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = get_session_factory()()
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
