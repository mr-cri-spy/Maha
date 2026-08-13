"""Knowledge Engine (Phase 6) — knowledge_sources, knowledge_documents, knowledge_chunks.

Revision ID: b60000000001
Revises: b50000000001
Create Date: 2026-08-14

Backend Schema §10 / DB-02 / DB-04 / DB-15: the canonical three-table spine for
the business-knowledge pipeline (source -> extract -> clean -> chunk -> embed ->
pgvector -> retrieve -> context). pgvector is provided by the Phase 3 extension
(`CREATE EXTENSION vector`, b20000000001); the `embedding` column is `vector(1536)`
on PostgreSQL with the HNSW cosine index (PostgreSQL-only DDL) and a portable
text representation elsewhere so the SQLite test suite compiles (Phase 3
precedent for dialect-scoped DDL).

Tenant isolation mirrors Phases 3-5: `organization_id` NOT NULL + CASCADE on
every row; documents/chunks attach through composite FKs
`(organization_id, source_id)` / `(organization_id, document_id)`. Additive only —
no existing table or constraint is altered (fully reversible downgrade).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.models.knowledge import KnowledgeVector

# revision identifiers, used by Alembic.
revision: str = "b60000000001"
down_revision: Union[str, Sequence[str], None] = "b50000000001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> sa.JSON:
    """Mirror the model's JSONB-on-PostgreSQL / JSON-elsewhere variant."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create the three Phase 6 knowledge tables."""
    op.create_table(
        "knowledge_sources",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("source_type", sa.String(20), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
        ),
        sa.Column("url", sa.String(2048), nullable=True),
        sa.Column("crawl_config", _jsonb(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("metadata", _jsonb(), nullable=True),
        sa.Column("last_ingested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "organization_id", "name", name="uq_knowledge_sources_org_name"
        ),
        # Composite unique keys so documents'/sources' composite FKs can target
        # this table on SQLite (requires an exact-match unique index).
        sa.UniqueConstraint(
            "organization_id", "id", name="uq_knowledge_sources_org_id"
        ),
        # Partial unique index (UniqueConstraint accepts no dialect WHERE) so
        # UPLOAD sources (url IS NULL) are unaffected; PostgreSQL only.
        sa.Index(
            "uq_knowledge_sources_org_type_url",
            "organization_id",
            "source_type",
            "url",
            unique=True,
            postgresql_where=sa.text("url IS NOT NULL"),
        ),
        sa.CheckConstraint(
            "source_type IN ('WEBSITE', 'UPLOAD')", name="chk_knowledge_sources_type"
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'DISABLED', 'ARCHIVED')",
            name="chk_knowledge_sources_status",
        ),
    )
    op.create_index(
        "ix_knowledge_sources_org_status",
        "knowledge_sources",
        ["organization_id", "status"],
    )

    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("document_type", sa.String(20), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("path", sa.String(2048), nullable=False),
        sa.Column(
            "ingestion_status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column("ingestion_error", _jsonb(), nullable=True),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("embed_model", sa.String(64), nullable=True),
        sa.Column("embed_dimensions", sa.Integer(), nullable=True),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("char_count", sa.Integer(), nullable=True),
        sa.Column("token_estimate", sa.Integer(), nullable=True),
        sa.Column("source_url", sa.String(2048), nullable=True),
        sa.Column("storage_slot", sa.String(2048), nullable=True),
        sa.Column("metadata", _jsonb(), nullable=True),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_id"],
            ["knowledge_sources.organization_id", "knowledge_sources.id"],
            ondelete="CASCADE",
            name="fk_knowledge_documents_org_source",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "source_id",
            "path",
            name="uq_knowledge_documents_org_source_path",
        ),
        # Composite unique key so chunks' (org, document_id) FK can target this
        # table on SQLite (requires an exact-match unique index).
        sa.UniqueConstraint(
            "organization_id", "id", name="uq_knowledge_documents_org_id"
        ),
        sa.CheckConstraint(
            "document_type IN ('PDF', 'DOCX', 'XLSX', 'TXT', 'MD', 'HTML', 'URL')",
            name="chk_knowledge_documents_type",
        ),
        sa.CheckConstraint(
            "ingestion_status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED',"
            " 'REINDEXING', 'DELETING')",
            name="chk_knowledge_documents_ingestion_status",
        ),
        sa.CheckConstraint("version >= 1", name="chk_knowledge_documents_version"),
        sa.CheckConstraint(
            "char_count IS NULL OR char_count >= 0",
            name="chk_knowledge_documents_char_count",
        ),
        sa.CheckConstraint(
            "token_estimate IS NULL OR token_estimate >= 0",
            name="chk_knowledge_documents_token_estimate",
        ),
    )
    op.create_index(
        "ix_knowledge_documents_org_source",
        "knowledge_documents",
        ["organization_id", "source_id"],
    )
    op.create_index(
        "ix_knowledge_documents_org_status",
        "knowledge_documents",
        ["organization_id", "ingestion_status"],
    )
    op.create_index(
        "ix_knowledge_documents_org_indexed",
        "knowledge_documents",
        ["organization_id", "indexed_at"],
    )

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "token_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("embedding", KnowledgeVector(dimensions=1536), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'ACTIVE'"),
        ),
        sa.Column("metadata", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["knowledge_documents.organization_id", "knowledge_documents.id"],
            ondelete="CASCADE",
            name="fk_knowledge_chunks_org_document",
        ),
        # Partial unique on (org, doc, position) for ACTIVE rows: the vector-write
        # dedupe backstop (§20) while SUPERSEDED rows (audit/rollback, §6.3) may
        # reuse positions during an atomic re-index.
        sa.Index(
            "uq_knowledge_chunks_org_doc_pos",
            "organization_id",
            "document_id",
            "position",
            unique=True,
            postgresql_where=sa.text("status = 'ACTIVE'"),
            sqlite_where=sa.text("status = 'ACTIVE'"),
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'SUPERSEDED')", name="chk_knowledge_chunks_status"
        ),
        sa.CheckConstraint("position >= 1", name="chk_knowledge_chunks_position_ge_one"),
        sa.CheckConstraint(
            "token_count >= 0", name="chk_knowledge_chunks_token_count_ge_zero"
        ),
    )
    op.create_index(
        "ix_knowledge_chunks_org_doc_status",
        "knowledge_chunks",
        ["organization_id", "document_id", "status"],
    )
    op.create_index(
        "ix_knowledge_chunks_embedding_hnsw",
        "knowledge_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_with={"m": 16, "ef_construction": 64},
        sqlite_where=sa.text("1=0"),
    )


def downgrade() -> None:
    """Drop only the three Phase 6 tables (reverse dependency order)."""
    op.drop_index(
        "ix_knowledge_chunks_embedding_hnsw", table_name="knowledge_chunks"
    )
    op.drop_table("knowledge_chunks")
    op.drop_index(
        "ix_knowledge_documents_org_indexed", table_name="knowledge_documents"
    )
    op.drop_index(
        "ix_knowledge_documents_org_status", table_name="knowledge_documents"
    )
    op.drop_index(
        "ix_knowledge_documents_org_source", table_name="knowledge_documents"
    )
    op.drop_table("knowledge_documents")
    op.drop_index(
        "ix_knowledge_sources_org_status", table_name="knowledge_sources"
    )
    op.drop_table("knowledge_sources")