"""Knowledge Engine models (Phase 6 — Backend Schema §10, DB-02/DB-04/DB-15).

Three canonical tables form the business-knowledge spine the AI Employee (and
Phase 7 chat) retrieves from:

- `knowledge_sources`      — a crawl target (WEBSITE) or upload entry (UPLOAD).
  Status is the lifecycle: DRAFT -> ACTIVE -> DISABLED/ARCHIVED.
- `knowledge_documents`    — one row per URL/page or uploaded file. `ingestion_status`
  is JOB progress on the row (PENDING -> PROCESSING -> READY | FAILED, plus
  REINDEXING/DELETING), mirroring `plans.generation_status` — never a lifecycle.
- `knowledge_chunks`       — chunk rows carrying the pgvector `embedding` column.

Tenant isolation follows Phases 3-5: `organization_id` NOT NULL + CASCADE on
every row; documents/chunks attach to their parent through composite FKs
`(organization_id, source_id)` / `(organization_id, document_id)` so a child can
never reference another organization's parent. Storage: raw binaries live behind
the `StorageService` abstraction (a `storage_slot` pointer, never PG blobs,
DB-15 / O-P6-STORE); parsed text used for chunking/retrieval stays in PG `TEXT`.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Text as TextType
from sqlalchemy.types import TypeDecorator, UserDefinedType

from app.models.base import (
    Base,
    CreatedByMixin,
    IntPkMixin,
    TenantMixin,
    TimestampMixin,
    jsonb_column,
)
from app.models.constants import (
    KNOWLEDGE_CHUNK_STATUSES,
    KNOWLEDGE_DOCUMENT_TYPES,
    KNOWLEDGE_INGESTION_STATUSES,
    KNOWLEDGE_SOURCE_STATUSES,
    KNOWLEDGE_SOURCE_TYPES,
)


def _enum_check(values: tuple[str, ...]) -> str:
    """Render a CHECK predicate string for a set of string constants."""
    return ", ".join(f"'{value}'" for value in values)


def _vec_bind(value: Any) -> Any:
    """Serialize a list[float] to the pgvector text input format."""
    if value is None or isinstance(value, str):
        return value
    return "[" + ",".join(f"{float(v):.16f}" for v in value) + "]"


def _vec_result(value: Any) -> list[float] | None:
    """Parse a pgvector string (or list) back into a list of floats."""
    if value is None:
        return None
    if isinstance(value, list):
        return [float(v) for v in value]
    text_value = str(value)
    if text_value.startswith("[") and text_value.endswith("]"):
        inner = text_value[1:-1].strip()
        if not inner:
            return []
        return [float(v) for v in inner.split(",")]
    return None


class _PgVector(UserDefinedType):
    """PostgreSQL-only `vector(N)` column type (pgvector extension)."""

    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kw: Any) -> str:  # noqa: ARG001
        return f"vector({self.dimensions})"

    def bind_processor(self, dialect: Any) -> Any:
        return _vec_bind

    def result_processor(self, dialect: Any, coltype: Any) -> Any:  # noqa: ARG001
        return _vec_result


class KnowledgeVector(TypeDecorator):
    """Embedding column: `vector(N)` on PostgreSQL, TEXT elsewhere.

    SQLite (fast unit tests) stores the same payload as text so the ORM
    compiles and the non-vector suite runs; distance assertions are
    `@pytest.mark.pg_only` (Phase 3 precedent). The stored text is pgvector's
    own `[...]` array format on both dialects, so SQLite tests can still
    deserialize and compute cosine similarity in Python.
    """

    cache_ok = True
    impl = TextType

    def __init__(self, dimensions: int = 1536) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(_PgVector(self.dimensions))
        return dialect.type_descriptor(TextType())

    def process_bind_param(self, value: Any, dialect: Any) -> Any:  # noqa: ARG001
        return _vec_bind(value)

    def process_result_value(self, value: Any, dialect: Any) -> Any:  # noqa: ARG001
        return _vec_result(value)


class KnowledgeSource(IntPkMixin, TimestampMixin, TenantMixin, CreatedByMixin, Base):
    """A crawl target or upload entry for one organization's knowledge."""

    __tablename__ = "knowledge_sources"
    __table_args__ = (
        # Composite unique key so documents' (org, source_id) FKs can target
        # this table (SQLite requires an exact-match unique index — Phase 5
        # precedent: `plans`/`tasks`).
        UniqueConstraint("organization_id", "id", name="uq_knowledge_sources_org_id"),
        # Same-org uniqueness: no duplicate names; one URL per source type.
        UniqueConstraint("organization_id", "name", name="uq_knowledge_sources_org_name"),
        # Partial unique index (UniqueConstraint accepts no dialect WHERE) so
        # UPLOAD sources (url NULL) are unaffected; PostgreSQL only.
        Index(
            "uq_knowledge_sources_org_type_url",
            "organization_id",
            "source_type",
            "url",
            unique=True,
            postgresql_where=text("url IS NOT NULL"),
        ),
        Index("ix_knowledge_sources_org_status", "organization_id", "status"),
        CheckConstraint(
            f"source_type IN ({_enum_check(KNOWLEDGE_SOURCE_TYPES)})",
            name="chk_knowledge_sources_type",
        ),
        CheckConstraint(
            f"status IN ({_enum_check(KNOWLEDGE_SOURCE_STATUSES)})",
            name="chk_knowledge_sources_status",
        ),
    )

    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    crawl_config: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # `metadata` is reserved by DeclarativeBase, so the mapped attribute is
    # `metadata_` while the underlying column stays `metadata` (§10).
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", jsonb_column(), nullable=True
    )
    last_ingested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class KnowledgeDocument(IntPkMixin, TimestampMixin, TenantMixin, CreatedByMixin, Base):
    """One URL/page or uploaded file; carries ingestion job state + import metadata."""

    __tablename__ = "knowledge_documents"
    __table_args__ = (
        # Composite unique key so chunks' (org, document_id) FKs can target this
        # table (SQLite requires an exact-match unique index — Phase 5 precedent).
        UniqueConstraint(
            "organization_id", "id", name="uq_knowledge_documents_org_id"
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_id"],
            ["knowledge_sources.organization_id", "knowledge_sources.id"],
            ondelete="CASCADE",
            name="fk_knowledge_documents_org_source",
        ),
        # Dedupe backstop for upload/crawl (a second delivery reuses the row).
        UniqueConstraint(
            "organization_id", "source_id", "path", name="uq_knowledge_documents_org_source_path"
        ),
        Index("ix_knowledge_documents_org_source", "organization_id", "source_id"),
        Index("ix_knowledge_documents_org_status", "organization_id", "ingestion_status"),
        Index("ix_knowledge_documents_org_indexed", "organization_id", "indexed_at"),
        CheckConstraint(
            f"document_type IN ({_enum_check(KNOWLEDGE_DOCUMENT_TYPES)})",
            name="chk_knowledge_documents_type",
        ),
        CheckConstraint(
            f"ingestion_status IN ({_enum_check(KNOWLEDGE_INGESTION_STATUSES)})",
            name="chk_knowledge_documents_ingestion_status",
        ),
        CheckConstraint("version >= 1", name="chk_knowledge_documents_version"),
        CheckConstraint(
            "char_count IS NULL OR char_count >= 0", name="chk_knowledge_documents_char_count"
        ),
        CheckConstraint(
            "token_estimate IS NULL OR token_estimate >= 0",
            name="chk_knowledge_documents_token_estimate",
        ),
    )

    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    document_type: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    path: Mapped[str] = mapped_column(String(2048), nullable=False)
    ingestion_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    ingestion_error: Mapped[dict[str, Any] | None] = mapped_column(jsonb_column(), nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    # Embedding anti-drift lock: the model + dimensions used at index time so
    # retrieval refuses a silent mix (§12, ERR_EMBEDDING_MODEL_MISMATCH).
    embed_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embed_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Parsed+cleaned text — the retrieval source of truth for MVP (TEXT, bounded).
    content_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    char_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_estimate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    # StorageService pointer (local:// or object-store slot) — never a PG blob.
    storage_slot: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", jsonb_column(), nullable=True
    )
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Worker lease (crash recovery, §16/§21) — mirrors task_runs.claimed_at/by.
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class KnowledgeChunk(IntPkMixin, TimestampMixin, TenantMixin, Base):
    """A retrievable text chunk with its pgvector embedding."""

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["knowledge_documents.organization_id", "knowledge_documents.id"],
            ondelete="CASCADE",
            name="fk_knowledge_chunks_org_document",
        ),
        # The vector-write dedupe backstop (§20): worker inserts are upserts on
        # (org, doc, position). Partial on ACTIVE so a re-index can retain the
        # SUPERSEDED set (audit/rollback, §6.3) while new ACTIVE chunks reuse
        # positions — a full uniqueness would make atomic re-index impossible.
        Index(
            "uq_knowledge_chunks_org_doc_pos",
            "organization_id",
            "document_id",
            "position",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
            sqlite_where=text("status = 'ACTIVE'"),
        ),
        # Funnel every vector scan to one org first, then one document.
        Index("ix_knowledge_chunks_org_doc_status", "organization_id", "document_id", "status"),
        # HNSW cosine index on the embedding column (PostgreSQL-only DDL;
        # SQLite gets a no-op partial index so tests compile — Phase 3 precedent).
        Index(
            "ix_knowledge_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_with={"m": 16, "ef_construction": 64},
            sqlite_where=text("1=0"),
        ),
        CheckConstraint(
            f"status IN ({_enum_check(KNOWLEDGE_CHUNK_STATUSES)})",
            name="chk_knowledge_chunks_status",
        ),
        CheckConstraint("position >= 1", name="chk_knowledge_chunks_position_ge_one"),
        CheckConstraint("token_count >= 0", name="chk_knowledge_chunks_token_count_ge_zero"),
    )

    document_id: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding: Mapped[list[float] | None] = mapped_column(
        KnowledgeVector(dimensions=1536), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="ACTIVE", server_default=text("'ACTIVE'")
    )
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", jsonb_column(), nullable=True
    )


__all__ = ["KnowledgeChunk", "KnowledgeDocument", "KnowledgeSource", "KnowledgeVector"]
