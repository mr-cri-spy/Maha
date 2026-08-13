"""Tenant-scoped repositories for the knowledge tables (Phase 6 §7/§8).

Extends the shared `TenantRepository` so every read/write applies the org
filter structurally before any row is returned. `organization_id` is always
injected from the request/worker context — never from client input (D-AUTH).
The document CAS-claim methods are the idempotency core (§20): each one is a
conditional UPDATE keyed on the current `ingestion_status`, so duplicate job
delivery and concurrent workers resolve to the SAME row transition.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.base_repository import TenantRepository, get_tenant_or_404
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeSource

# Target status per claim key lookup: used to validate non-trivial claims.
_CLAIM_TARGETS: dict[str, str] = {
    "PROCESSING": "PROCESSING",
    "REINDEXING": "REINDEXING",
    "DELETING": "DELETING",
}


def _rowcount(result: Any) -> int:
    """DBAPI cursor rowcount without the SQLA 2.0 Result typing surprise."""
    return getattr(result, "rowcount", 0) or 0


class SourceRepository(TenantRepository[KnowledgeSource]):
    """Source CRUD scoped to one organization."""

    def __init__(self, db: Session, organization_id: int) -> None:
        super().__init__(db, KnowledgeSource, organization_id)

    def scoped_documents(self, source_id: int) -> list[KnowledgeDocument]:
        return (
            self._db.query(KnowledgeDocument)
            .filter(
                KnowledgeDocument.organization_id == self._organization_id,
                KnowledgeDocument.source_id == source_id,
            )
            .order_by(KnowledgeDocument.id.desc())
            .all()
        )

    def counts(self, source_id: int) -> dict[str, int]:
        """Documents + ready chunks for a source (detail view)."""
        documents = int(
            self._db.scalar(
                select(func.count(KnowledgeDocument.id)).where(
                    KnowledgeDocument.organization_id == self._organization_id,
                    KnowledgeDocument.source_id == source_id,
                )
            )
            or 0
        )
        chunks = int(
            self._db.scalar(
                select(func.count(KnowledgeChunk.id))
                .join(
                    KnowledgeDocument,
                    KnowledgeDocument.id == KnowledgeChunk.document_id,
                )
                .where(
                    KnowledgeDocument.organization_id == self._organization_id,
                    KnowledgeDocument.source_id == source_id,
                    KnowledgeChunk.status == "ACTIVE",
                )
            )
            or 0
        )
        return {"documents": documents, "ready_chunks": chunks}


class DocumentRepository(TenantRepository[KnowledgeDocument]):
    """Document CRUD scoped to one organization."""

    def __init__(self, db: Session, organization_id: int) -> None:
        super().__init__(db, KnowledgeDocument, organization_id)

    def scoped_source(self, source_id: int) -> KnowledgeSource:
        """Resolve a source within this org (404 on cross-tenant)."""
        return get_tenant_or_404(self._db, KnowledgeSource, source_id, self._organization_id)

    def list_filtered(
        self,
        *,
        source_id: int | None = None,
        ingestion_status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[KnowledgeDocument]:
        query = self._db.query(KnowledgeDocument).filter(
            KnowledgeDocument.organization_id == self._organization_id
        )
        if source_id is not None:
            query = query.filter(KnowledgeDocument.source_id == source_id)
        if ingestion_status is not None:
            query = query.filter(KnowledgeDocument.ingestion_status == ingestion_status)
        return query.order_by(KnowledgeDocument.id.desc()).offset(offset).limit(limit).all()

    def ready_chunk_count(self, document_id: int) -> int:
        """Active chunk count for a document (detail/reconcile)."""
        return int(
            self._db.scalar(
                select(func.count(KnowledgeChunk.id)).where(
                    KnowledgeChunk.organization_id == self._organization_id,
                    KnowledgeChunk.document_id == document_id,
                    KnowledgeChunk.status == "ACTIVE",
                )
            )
            or 0
        )

    def claim(self, document_id: int, *, from_status: str, to_status: str) -> bool:
        """CAS claim: transition `from_status`->`to_status` on exactly one row.

        Returns True only when exactly one row moved (rowcount==1). A failed
        CAS means another delivery/worker won — the caller must no-op.
        """
        result = self._db.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == self._organization_id,
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.ingestion_status == from_status,
            )
            .values(
                ingestion_status=to_status,
                claimed_at=func.now(),
                claimed_by=to_status,
            )
        )
        return _rowcount(result) == 1

    def mark_ready(self, document_id: int, **values: Any) -> bool:
        """READY once a NEW chunk set has replaced the old (from PROCESSING/REINDEXING)."""
        result = self._db.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == self._organization_id,
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.ingestion_status.in_(("PROCESSING", "REINDEXING")),
            )
            .values(
                ingestion_status="READY",
                indexed_at=func.now(),
                claimed_at=None,
                claimed_by=None,
                **values,
            )
        )
        return _rowcount(result) == 1

    def resume_ready(self, document_id: int) -> bool:
        """REINDEXING -> READY without touching chunk sets (failed re-index
        restores the previous READY state; the old ACTIVE set is still intact
        because the replace transaction rolled back)."""
        result = self._db.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == self._organization_id,
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.ingestion_status == "REINDEXING",
            )
            .values(
                ingestion_status="READY",
                claimed_at=None,
                claimed_by=None,
            )
        )
        return _rowcount(result) == 1

    def mark_failed(self, document_id: int, *, code: str, message: str) -> bool:
        """Terminal FAILED with a typed ingestion_error (never a crash)."""
        result = self._db.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == self._organization_id,
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.ingestion_status.in_(("PENDING", "PROCESSING")),
            )
            .values(
                ingestion_status="FAILED",
                ingestion_error={"code": code, "message": message},
                claimed_at=None,
                claimed_by=None,
            )
        )
        return _rowcount(result) == 1

    def bump_version(self, document_id: int, to_version: int) -> bool:
        """Set the document version (serialized within the REINDEXING claim)."""
        result = self._db.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == self._organization_id,
                KnowledgeDocument.id == document_id,
            )
            .values(version=to_version)
        )
        return _rowcount(result) == 1

    def insert_chunk(
        self,
        *,
        document_id: int,
        position: int,
        content: str,
        token_count: int,
        embedding: list[float],
        metadata_: dict[str, Any] | None,
    ) -> KnowledgeChunk:
        """Insert one ACTIVE chunk (partial unique index backstops duplicates)."""
        row = KnowledgeChunk(
            organization_id=self._organization_id,
            document_id=document_id,
            position=position,
            content=content,
            token_count=token_count,
            embedding=embedding,
            status="ACTIVE",
            metadata_=metadata_,
        )
        self._db.add(row)
        return row

    def supersede_chunks(self, document_id: int) -> int:
        """Suspend the previous ACTIVE chunk set (SUPERSEDED, kept for audit).

        Runs in the SAME transaction as the new insert; the partial unique
        index permits position reuse once old rows leave ACTIVE (§20/§21).
        """
        result = self._db.execute(
            update(KnowledgeChunk)
            .where(
                KnowledgeChunk.organization_id == self._organization_id,
                KnowledgeChunk.document_id == document_id,
                KnowledgeChunk.status == "ACTIVE",
            )
            .values(status="SUPERSEDED")
        )
        return _rowcount(result)

    def delete_chunks(self, document_id: int) -> int:
        """Hard-delete all chunk rows (used by cooperative document delete)."""
        # The composite FK cascades on document deletion, but this explicit
        # sweep keeps the doc row discoverable while DELETING is in flight.
        from sqlalchemy import delete as sa_delete

        result = self._db.execute(
            sa_delete(KnowledgeChunk).where(
                KnowledgeChunk.organization_id == self._organization_id,
                KnowledgeChunk.document_id == document_id,
            )
        )
        return _rowcount(result)


def get_document_ready(
    db: Session, organization_id: int, document_id: int
) -> KnowledgeDocument:
    """Resolve a doc within the org (404 on cross-tenant)."""
    return get_tenant_or_404(db, KnowledgeDocument, document_id, organization_id)


__all__ = [
    "DocumentRepository",
    "SourceRepository",
    "get_document_ready",
]
