"""Pytest fixtures for the MAHA backend.

Tests run against PostgreSQL when `TEST_DATABASE_URL` is provided (CI service
container) and default to an in-memory SQLite database otherwise, so no
Postgres/Redis is required on dev machines. Tokens are minted locally with a
test Supabase-style JWT secret.
"""

import os
import time
from collections.abc import Callable, Generator
from datetime import timedelta
from typing import Any, cast

import jwt
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.main import create_app
from config.database import Base, get_engine, get_session_factory, reset_engine
from config.settings import get_settings

TEST_JWT_SECRET = "test-supabase-jwt-secret-with-enough-entropy"
TEST_JWT_ISSUER = "https://gbjnhlsgakefjfkcxjck.supabase.co/auth/v1"
TEST_JWT_AUDIENCE = "authenticated"
TEST_DATABASE_URL = "sqlite+pysqlite:///:memory:"


def _resolve_test_database_url() -> str:
    """Use the CI-provided PostgreSQL URL, defaulting to in-memory SQLite."""
    return os.environ.get("TEST_DATABASE_URL") or TEST_DATABASE_URL


@event.listens_for(sa.Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record) -> None:
    """Enforce FK constraints on SQLite (off by default in the driver)."""
    driver = type(dbapi_connection).__module__.split(".")[0]
    if driver == "sqlite3":
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _truncate_tables(engine) -> None:
    """Reset all rows and identity sequences on the shared PostgreSQL DB."""
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    if not tables:
        return
    with engine.begin() as connection:
        connection.execute(sa.text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture()
def app_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Point the app at the test DB + Supabase JWT config.

    In-memory SQLite gets a fresh engine (hence a fresh database) per test.
    The shared PostgreSQL engine is created once and reused, with tables
    truncated between tests so every test still starts from a clean slate.
    """
    database_url = _resolve_test_database_url()
    memory_sqlite = database_url.startswith("sqlite") and ":memory:" in database_url
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("SUPABASE_JWT_ISSUER", TEST_JWT_ISSUER)
    monkeypatch.setenv("SUPABASE_JWT_AUDIENCE", TEST_JWT_AUDIENCE)
    # Phase 5 jobs run inline in the API process (no broker) during tests.
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")
    get_settings.cache_clear()

    if memory_sqlite:
        reset_engine()
        engine = get_engine()
        Base.metadata.create_all(engine)
        yield
        get_settings.cache_clear()
        reset_engine()
        return

    # Shared database (PostgreSQL in CI): reuse the engine across tests —
    # recreating it per test would leak pooled connections and exhaust the
    # server (default max_connections=100).
    engine = get_engine()
    Base.metadata.create_all(engine)
    yield
    _truncate_tables(engine)
    get_settings.cache_clear()


def _session_factory() -> Generator[Session, None, None]:
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def db(app_env: None) -> Generator[Session, None, None]:
    """A direct database session for arranging test data."""
    yield from _session_factory()


@pytest.fixture()
def client(app_env: None) -> Generator[TestClient, None, None]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture()
def mint_token(app_env: None) -> Callable[..., str]:
    """Return a factory that mints Supabase-style access tokens."""

    def _mint(
        sub: str,
        *,
        email: str | None = None,
        exp_offset: timedelta = timedelta(hours=1),
        audience: str = TEST_JWT_AUDIENCE,
        issuer: str | None = TEST_JWT_ISSUER,
        claims: dict | None = None,
        algorithm: str = "HS256",
    ) -> str:
        now = int(time.time())
        payload = {
            "sub": sub,
            "email": email or f"{sub}@example.com",
            "aud": audience,
            "exp": now + int(exp_offset.total_seconds()),
            "iat": now,
        }
        if issuer is not None:
            payload["iss"] = issuer
        if claims:
            payload.update(claims)
        # types-PyJWT models encode as bytes, but pyjwt returns str here.
        return cast(str, jwt.encode(payload, TEST_JWT_SECRET, algorithm=algorithm))

    return _mint


@pytest.fixture()
def auth_header(
    mint_token: Callable[..., str],
) -> Callable[..., dict[str, str]]:
    """Return an Authorization header for a minted token."""

    def _header(sub: str, **kwargs: Any) -> dict[str, str]:
        return {"Authorization": f"Bearer {mint_token(sub, **kwargs)}"}

    return _header
