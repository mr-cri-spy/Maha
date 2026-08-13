"""Migration chain round-trip test (upgrade → downgrade → upgrade).

Runs the full Alembic chain (baseline → b60000000001) against a scratch SQLite
database, then back down to base and up again, verifying that every migration
in the Phase 3-6 sequence is reversible and idempotent with respect to
re-applying (the CI job additionally exercises this against real PostgreSQL).
"""

import os
from pathlib import Path

import pytest
from alembic.config import Config

from alembic import command
from config.settings import get_settings


def _round_trip_database_url() -> str | None:
    """Use TEST_DATABASE_URL (CI PostgreSQL) when set; otherwise None.

    The upgrade/downgrade chain alters CHECK constraints and composite FKs,
    which SQLite cannot do in place (only PostgreSQL supports those ALTERs).
    SQLite is covered by the schema + offline-SQL checks instead.
    """
    return os.environ.get("TEST_DATABASE_URL")


def test_migrations_upgrade_downgrade_upgrade(tmp_path: Path, monkeypatch) -> None:
    database_url = _round_trip_database_url()
    if database_url is None:
        pytest.skip("migration round-trip requires PostgreSQL (TEST_DATABASE_URL)")
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)

    # upgrade to head (b60000000001, phase 6)
    command.upgrade(cfg, "head")
    current_after_up = _current_revisions(cfg)
    assert "b60000000001" in current_after_up

    # downgrade to base
    command.downgrade(cfg, "base")
    assert _current_revisions(cfg) == set()

    # upgrade again: must succeed from a clean base
    command.upgrade(cfg, "head")
    current_after_second_up = _current_revisions(cfg)
    assert "b60000000001" in current_after_second_up


def _current_revisions(cfg: Config) -> set[str]:

    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import create_engine

    engine = create_engine(cfg.get_main_option("sqlalchemy.url"))
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection)
            return set(context.get_current_heads() or ())
    finally:
        engine.dispose()


def test_phase3_migrations_present_in_chain() -> None:
    """The Phase 3/4 revisions exist and form one linear chain."""
    from alembic.script import ScriptDirectory

    script_dir = Path(__file__).resolve().parents[1] / "alembic"
    script = ScriptDirectory(str(script_dir))
    revisions = {rev.revision for rev in script.walk_revisions()}

    expected = {
        "b20000000001",
        "b20000000002",
        "b20000000003",
        "b20000000004",
        "b20000000005",
        "b20000000006",
        "b40000000001",
        "b40000000002",
        "b50000000001",
        "b60000000001",
    }
    assert expected <= revisions

    chain = {rev.revision: rev.down_revision for rev in script.walk_revisions()}
    assert chain["b20000000001"] == "a1b2c3d4e5f6"
    assert chain["b20000000002"] == "b20000000001"
    assert chain["b20000000003"] == "b20000000002"
    assert chain["b20000000004"] == "b20000000003"
    assert chain["b20000000005"] == "b20000000004"
    assert chain["b20000000006"] == "b20000000005"
    assert chain["b40000000001"] == "b20000000006"
    assert chain["b40000000002"] == "b40000000001"
    assert chain["b50000000001"] == "b40000000002"
    assert chain["b60000000001"] == "b50000000001"
