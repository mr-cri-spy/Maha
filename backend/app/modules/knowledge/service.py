"""KnowledgeService (Phase 6 §9/§17) — API-facing orchestration.

Orchestrates the request surfaces:

- Source CRUD + lifecycle transitions (via `knowledge/state`, never direct sets).
- Upload: validate size/type/magic, store raw bytes via `StorageService`
  (never PG blobs), create PENDING document rows, enqueue `knowledge.ingest`.
- Re-index / delete (both audited, both through CAS claims).
- Retrieval (delegates to `RetrievalService`), logged as `knowledge.retrieve`.

The HTTP layer stays thin; every mutation is audited with the tenant + actor.
This service holds NO raw document content beyond the bounded preview/query —
full text only ever lives on the document row / storage slot.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.models.constants import MAX_UPLOAD_BYTES
from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.knowledge.errors import (
    SourceStateError,
    UploadValidationError,
)
from app.modules.knowledge.parsers import detect_document_type, magic_document_type
from app.modules.knowledge.queue import enqueue_crawl, enqueue_ingest
from app.modules.knowledge.repositories import DocumentRepository, SourceRepository
from app.modules.knowledge.retrieval import RetrievalService
from app.modules.knowledge.schemas import (
    Citation,
    RetrievedResult,
    RetrieveRequest,
    RetrieveResponse,
)
from app.modules.knowledge.state import transition_source
from config.logging import get_logger

logger = get_logger(__name__)

# Extension + MIME allowlist (SEC-11 upload guards). Detection is server-side:
# the magic bytes override the filename when they disagree (never trust client).
_ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".txt", ".md", ".markdown", ".html", ".htm"}
_ALLOWED_MIMES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain",
    "text/markdown",
    "text/html",
    "application/octet-stream",  # some browsers/tools report generic octet-stream
}
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")


class KnowledgeService:
    """Org-scoped knowledge operations for the API."""

    def __init__(self, db: Session, organization_id: int) -> None:
        self._db = db
        self._organization_id = organization_id
        self._sources = SourceRepository(db, organization_id)
        self._documents = DocumentRepository(db, organization_id)

    # --- sources -------------------------------------------------------------
    def create_source(
        self,
        *,
        source_type: str,
        name: str,
        url: str | None,
        description: str | None,
        crawl_config: dict[str, Any] | None,
        metadata: dict[str, Any] | None,
        created_by_user_id: int,
    ) -> Any:
        name = name.strip()
        if not name:
            raise SourceStateError("Source name must not be empty", code="ERR_SOURCE_INVALID")
        if source_type == "WEBSITE" and not url:
            raise SourceStateError(
                "A WEBSITE source requires a url", code="ERR_SOURCE_INVALID"
            )
        source = self._sources.create(
            source_type=source_type,
            name=name,
            url=(url or "").strip() or None,
            description=description,
            crawl_config=crawl_config,
            metadata_=metadata,
            status="DRAFT",
            created_by_user_id=created_by_user_id,
        )
        record_audit(
            self._db,
            action=events.KNOWLEDGE_SOURCE_CREATED,
            resource_type="knowledge_source",
            resource_id=str(source.id),
            organization_id=self._organization_id,
            user_id=created_by_user_id,
            details={
                "source_type": source.source_type,
                "status": "DRAFT",
                "name": source.name,
            },
        )
        return source

    def get_source(self, source_id: int) -> Any:
        return self._sources.get_or_404(source_id)

    def list_sources(
        self, *, source_type: str | None = None, status: str | None = None
    ) -> list[Any]:
        query = self._sources.scoped_query()
        if source_type:
            query = query.filter(self._sources.model.source_type == source_type)
        if status:
            query = query.filter(self._sources.model.status == status)
        return query.order_by(self._sources.model.id.desc()).all()

    def source_detail(self, source_id: int) -> tuple[Any, dict[str, int]]:
        source = self._sources.get_or_404(source_id)
        return source, self._sources.counts(source_id)

    def update_source(
        self,
        source_id: int,
        *,
        data: dict[str, Any],
        acting_user_id: int,
    ) -> Any:
        source = self._sources.get_or_404(source_id)
        for key in ("name", "description", "crawl_config", "metadata"):
            if key in data:
                setattr(source, key, data[key])
        self._db.commit()
        self._db.refresh(source)
        record_audit(
            self._db,
            action=events.KNOWLEDGE_SOURCE_UPDATED,
            resource_type="knowledge_source",
            resource_id=str(source_id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            details={"name": source.name, "status": source.status},
        )
        return source

    def source_status(
        self, source_id: int, *, action: str, acting_user_id: int
    ) -> Any:
        source = self._sources.get_or_404(source_id)
        target = transition_source(source.status, action)
        old = source.status
        source.status = target
        self._db.commit()
        self._db.refresh(source)
        record_audit(
            self._db,
            action=events.KNOWLEDGE_SOURCE_STATUS_CHANGED,
            resource_type="knowledge_source",
            resource_id=str(source_id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            details={"from": old, "to": target},
        )
        return source

    def delete_source(self, source_id: int, *, acting_user_id: int) -> int:
        self._sources.get_or_404(source_id)
        # Capture storage slots BEFORE the rows go (deletion consistency: the
        # raw binaries must not be orphaned when their index rows are dropped).
        docs = self._sources.scoped_documents(source_id)
        slots = [d.storage_slot for d in docs if d.storage_slot]
        # Composite FKs cascade documents -> chunks in the DB.
        self._db.query(self._documents.model).filter(
            self._documents.model.organization_id == self._organization_id,
            self._documents.model.source_id == source_id,
        ).delete(synchronize_session=False)
        self._sources.delete(source_id)
        self._best_effort_storage_delete(slots)
        record_audit(
            self._db,
            action=events.KNOWLEDGE_SOURCE_DELETED,
            resource_type="knowledge_source",
            resource_id=str(source_id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            details={"cascade": True},
        )
        return source_id

    # --- documents -----------------------------------------------------------
    def list_documents(
        self, *, source_id: int | None, ingestion_status: str | None
    ) -> list[Any]:
        return self._documents.list_filtered(
            source_id=source_id, ingestion_status=ingestion_status
        )

    def get_document(self, document_id: int) -> Any:
        return self._documents.get_or_404(document_id)

    def upload(
        self,
        *,
        source_id: int,
        files: list[tuple[str, bytes, str | None]],  # (filename, data, mime=None)
        requested_by_user_id: int,
    ) -> tuple[list[int], list[dict[str, Any]]]:
        """Validate + persist uploaded files; returns (doc_ids, rejections).

        Validation is entirely server-side: size cap, extension allowlist,
        magic-byte sniff, and parser compatibility. Raw bytes go to
        `StorageService`; the DB keeps a `storage_slot` pointer + parsed text.
        """
        source = self._sources.get_or_404(source_id)
        if source.status not in ("DRAFT", "ACTIVE", "DISABLED"):
            raise UploadValidationError(
                "Cannot upload to a non-editable source", code="ERR_UPLOAD_SOURCE_STATE"
            )
        accepted_ids: list[int] = []
        rejections: list[dict[str, Any]] = []
        from app.modules.knowledge.storage import get_storage_service

        storage = get_storage_service()
        for filename, data, _mime in files:
            rejection = self._validate_upload(filename, data)
            if rejection is not None:
                rejections.append(rejection)
                continue
            doc_type = detect_document_type(filename, data)
            if doc_type not in ("PDF", "DOCX", "XLSX", "TXT", "MD", "HTML"):
                rejections.append(
                    self._rejection(filename, "Unsupported or spoofed file type", "ERR_UPLOAD_TYPE")
                )
                continue
            content_hash = hashlib.sha256(data).hexdigest()
            # Dedupe backstop: same (org, source, path + hash) reuses the row.
            existing = (
                self._db.query(self._documents.model)
                .filter(
                    self._documents.model.organization_id == self._organization_id,
                    self._documents.model.source_id == source_id,
                    self._documents.model.path == filename,
                )
                .one_or_none()
            )
            if existing is not None and existing.content_hash == content_hash:
                rejections.append(
                    {
                        "filename": filename,
                        "reason": "Already indexed (identical content)",
                        "code": "ERR_UPLOAD_DUPLICATE",
                    }
                )
                continue
            if existing is not None:
                # Same name, different content -> replace (re-ingest path bump).
                existing.content_hash = content_hash
                existing.ingestion_status = "PENDING"
                existing.ingestion_error = None
                existing.version = existing.version + 1
                # Storage slot is refreshed with the current document id.
                existing.storage_slot = storage.store(
                    organization_id=self._organization_id,
                    document_id=existing.id,
                    filename=filename,
                    data=data,
                )
                self._db.commit()
                self._db.refresh(existing)
                accepted_ids.append(existing.id)
                record_audit(
                    self._db,
                    action=events.KNOWLEDGE_DOCUMENT_UPLOADED,
                    resource_type="knowledge_document",
                    resource_id=str(existing.id),
                    organization_id=self._organization_id,
                    user_id=requested_by_user_id,
                    details={
                        "source_id": source_id,
                        "document_type": doc_type,
                        "filename": filename,
                        "bytes": len(data),
                        "replaced": True,
                    },
                )
                enqueue_ingest(
                    organization_id=self._organization_id,
                    document_id=existing.id,
                    requested_by_user_id=requested_by_user_id,
                )
                continue
            # Create the row BEFORE enqueue (idempotency anchor, §20); flush to
            # obtain the id so the storage slot is tenant + document addressed.
            document = self._documents.model(
                organization_id=self._organization_id,
                source_id=source_id,
                document_type=doc_type,
                title=filename,
                path=filename,
                ingestion_status="PENDING",
                version=1,
                content_hash=content_hash,
                char_count=None,
                token_estimate=None,
                source_url=None,
                created_by_user_id=requested_by_user_id,
            )
            self._db.add(document)
            self._db.flush()
            document.storage_slot = storage.store(
                organization_id=self._organization_id,
                document_id=document.id,
                filename=filename,
                data=data,
            )
            self._db.commit()
            self._db.refresh(document)
            accepted_ids.append(document.id)
            record_audit(
                self._db,
                action=events.KNOWLEDGE_DOCUMENT_UPLOADED,
                resource_type="knowledge_document",
                resource_id=str(document.id),
                organization_id=self._organization_id,
                user_id=requested_by_user_id,
                details={
                    "source_id": source_id,
                    "document_type": doc_type,
                    "filename": filename,
                    "bytes": len(data),
                },
            )
            enqueue_ingest(
                organization_id=self._organization_id,
                document_id=document.id,
                requested_by_user_id=requested_by_user_id,
            )
        return accepted_ids, rejections

    def reindex(self, document_id: int, *, acting_user_id: int) -> Any:
        document = self._documents.get_or_404(document_id)
        if document.ingestion_status != "READY":
            raise SourceStateError(
                "Only READY documents can be re-indexed",
                code="ERR_REINDEX_NOT_READY",
            )
        # Cooperative re-index is enqueued (worker owns the REINDEXING claim);
        # the `reindex` marker keeps redelivered ingest jobs from re-indexing.
        enqueue_ingest(
            organization_id=self._organization_id,
            document_id=document.id,
            requested_by_user_id=acting_user_id,
            reindex=True,
        )
        record_audit(
            self._db,
            action=events.KNOWLEDGE_DOCUMENT_REINDEXED,
            resource_type="knowledge_document",
            resource_id=str(document_id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            details={"requested": True, "actor": "user"},
        )
        return document

    def delete_document(self, document_id: int, *, acting_user_id: int) -> int:
        document = self._documents.get_or_404(document_id)
        slot = document.storage_slot
        # Hard delete chunks + row (composite FK cascades; explicit for clarity).
        self._documents.delete_chunks(document_id)
        self._documents.delete(document_id)
        # Deletion consistency: remove the raw binary from storage too.
        self._best_effort_storage_delete([slot])
        record_audit(
            self._db,
            action=events.KNOWLEDGE_DOCUMENT_DELETED,
            resource_type="knowledge_document",
            resource_id=str(document_id),
            organization_id=self._organization_id,
            user_id=acting_user_id,
            details={"source_id": document.source_id},
        )
        return document_id

    def trigger_crawl(self, source_id: int, *, acting_user_id: int) -> Any:
        source = self._sources.get_or_404(source_id)
        if source.source_type != "WEBSITE":
            raise SourceStateError(
                "Only WEBSITE sources can be crawled", code="ERR_CRAWL_SOURCE"
            )
        enqueue_crawl(
            organization_id=self._organization_id,
            source_id=source_id,
            requested_by_user_id=acting_user_id,
        )
        return source

    # --- retrieval -----------------------------------------------------------
    def retrieve(self, payload: RetrieveRequest, *, user_id: int | None) -> RetrieveResponse:
        retrieval = RetrievalService(self._db)
        context = retrieval.retrieve(
            organization_id=self._organization_id,
            query=payload.query,
            k=payload.k,
            min_score=payload.min_score,
            source_id=payload.source_id,
            document_id=payload.document_id,
            user_id=user_id,
        )
        record_audit(
            self._db,
            action=events.KNOWLEDGE_RETRIEVE,
            resource_type="knowledge_query",
            organization_id=self._organization_id,
            user_id=user_id,
            details={
                "query_budget": len(payload.query),
                "k": payload.k,
                "result_count": len(context.retrieved),
                "model": context.model,
            },
        )
        results = [
            RetrievedResult(
                chunk_id=r.chunk_id,
                content=r.content,
                citation=Citation(
                    source_id=r.source_id,
                    source_name=r.source_name,
                    document_id=r.document_id,
                    document_title=r.document_title,
                    document_type=r.document_type,
                    url=r.url,
                    position=r.position,
                    page=r.page,
                    heading=r.heading,
                    version=r.version,
                    score=round(r.score, 4),
                ),
            )
            for r in context.retrieved
        ]
        return RetrieveResponse(
            query=context.query,
            results=results,
            total_estimate=context.total_estimate,
            model=context.model,
            dimensions=context.dimensions,
        )

    # --- validation helpers --------------------------------------------------
    _EXT_TO_MAGIC_TYPE = {
        ".pdf": "PDF",
        ".docx": "DOCX",
        ".xlsx": "XLSX",
        ".html": "HTML",
        ".htm": "HTML",
        ".md": None,
        ".markdown": None,
        ".txt": None,
    }

    def _validate_upload(self, filename: str, data: bytes) -> dict[str, Any] | None:
        if len(data) > MAX_UPLOAD_BYTES:
            return self._rejection(
                filename,
                f"File exceeds the {MAX_UPLOAD_BYTES // 1024 // 1024} MB limit",
                "ERR_UPLOAD_SIZE",
            )
        if not data:
            return self._rejection(filename, "Empty file", "ERR_UPLOAD_EMPTY")
        lower = filename.lower()
        extension = next(
            (ext for ext in _ALLOWED_EXTENSIONS if lower.endswith(ext)), None
        )
        if extension is None:
            return self._rejection(
                filename,
                "File type not allowed (pdf/docx/xlsx/txt/md/html only)",
                "ERR_UPLOAD_TYPE",
            )
        # Server-side sniff (SEC-04/§9): a binary magic that disagrees with the
        # extension is a spoof and is rejected — never parsed.
        magic = magic_document_type(data)
        expected = self._EXT_TO_MAGIC_TYPE.get(extension)
        if magic is not None and expected is not None and magic != expected:
            return self._rejection(
                filename,
                "File content does not match its extension",
                "ERR_UPLOAD_SPOOF",
            )
        return None

    @staticmethod
    def _best_effort_storage_delete(slots: Sequence[str | None]) -> None:
        """Remove raw storage objects after their index rows are gone.

        Best-effort on purpose: the DB row is authoritative; an OSError here
        must never fail the (already-committed) delete. Cross-tenant safety is
        already handled by the storage layer's slot validation (storage root +
        org/document component checks).
        """
        if not any(slots):
            return
        from app.modules.knowledge.storage import get_storage_service

        storage = get_storage_service()
        for slot in slots:
            if not slot:
                continue
            try:
                storage.delete(slot)
            except Exception as exc:  # noqa: BLE001 - best-effort cleanup
                logger.warning(
                    "knowledge.storage.gc_failed",
                    extra={"slot": slot, "error": str(exc)[:200]},
                )

    @staticmethod
    def _rejection(filename: str, reason: str, code: str) -> dict[str, Any]:
        return {"filename": filename, "reason": reason, "code": code}


def preview_text(text: str | None, *, max_chars: int = 6_000) -> str:
    """Bounded content preview for the document detail endpoint (never raw)."""
    if not text:
        return ""
    return text[:max_chars]


__all__ = ["KnowledgeService", "preview_text"]
