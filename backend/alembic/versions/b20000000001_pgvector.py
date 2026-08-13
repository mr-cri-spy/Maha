"""pgvector infrastructure (Phase 3 database foundation)

Revision ID: b20000000001
Revises: a1b2c3d4e5f6
Create Date: 2026-08-13

Enables the pgvector extension as infrastructure only (DB-02). Knowledge
tables, embeddings, vector search and retrieval are deliberately NOT part of
Phase 3 — they land with the Knowledge Engine (Phase 6). The extension is
idempotent and requires a PostgreSQL image that ships pgvector
(`pgvector/pgvector:pg16`); SQLite test runs skip this migration entirely.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa  # noqa: F401  (kept for consistency with sibling revisions)


# revision identifiers, used by Alembic.
revision: str = "b20000000001"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Enable the vector extension on PostgreSQL (no-op elsewhere)."""
    bind = op.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    """Remove the extension if nothing depends on it (Phase 3 does not)."""
    bind = op.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        op.execute("DROP EXTENSION IF EXISTS vector")
