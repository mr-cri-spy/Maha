"""IngestionService (Phase 6 §9/§10/§11/§12) — the parse→clean→chunk→embed→store job.

Two entry surfaces, both driving the SAME pipeline:

- `ingest_document(...)`: the `knowledge.ingest` worker entry. CAS-claims
  PENDING→PROCESSING, then parse→clean→chunk→embed→insert chunks→READY. A
  failure marks the document FAILED with a typed `ingestion_error` (never a
  crash, never a silent partial READY — §21).
- `reindex_document(...)`: re-index path; claims READY→REINDEXING, bumps
  `version`, replaces the chunk set atomically (old ACTIVE→SUPERSEDED, new
  ACTIVE inserted) and returns to READY. Old set is retained until commit.

Worker identity: the DOCUMENT row is the idempotency anchor; the CAS claim
means a duplicate delivery no-ops (§20). Storage of raw bytes (upload path) is
handled by the API/service layer via `StorageService`; here we only read what we
need from the already-stored doc.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from sqlalchemy.orm import Session

from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.knowledge.chunker import chunk_text, estimate_tokens
from app.modules.knowledge.clean import clean_text
from app.modules.knowledge.embeddings import EmbeddingService
from app.modules.knowledge.errors import (
    ChunkBudgetError,
    EmptyContentError,
    IngestStateError,
    ParseError,
)
from app.modules.knowledge.parsers import ParsedDocument, parse_document
from app.modules.knowledge.repositories import DocumentRepository
from app.modules.knowledge.state import transition_document
from config.logging import get_logger

logger = get_logger(__name__)

_PAGE_RE = re.compile(r"\[Page (\d+)\]")


def _hash_text(text: str) -> str:
    """Stable SHA-256 over the cleaned text (content-change detection)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class IngestionService:
    """Parses + chunks + embeds one document into the vector store."""

    def __init__(
        self,
        db: Session,
        organization_id: int,
        *,
        embedder: EmbeddingService | None = None,
    ) -> None:
        self._db = db
        self._organization_id = organization_id
        self._documents = DocumentRepository(db, organization_id)
        self._embedder = embedder or EmbeddingService(db)

    # --- job bodies ---------------------------------------------------------
    def ingest_document(
        self, document_id: int, *, user_id: int | None = None, reindex: bool = False
    ) -> None:
        """Worker entry: claim PENDING→PROCESSING, run the pipeline, READY/FAILED.

        A claim that loses the CAS (row already PROCESSING/READY/FAILED) is a
        duplicate delivery and no-ops — the document row is the anchor (§20).
        `reindex=True` (set ONLY by the re-index endpoint) routes a READY row
        through READY→REINDEXING instead — a plain redelivery never does.
        """
        if reindex:
            self.reindex_document(document_id, user_id=user_id)
            return
        document = self._documents.get(document_id)
        if document is None:
            return  # deleted before the job ran -> nothing to do
        if document.ingestion_status != "PENDING":
            # Duplicate delivery of a terminal/in-flight row: no-op (§20).
            # Exception: a READY row with no ACTIVE chunks yet (e.g. a doc whose
            # row was pre-marked READY) still needs its first chunk set populated
            # at the CURRENT version — never a version bump.
            if (
                document.ingestion_status == "READY"
                and self._documents.ready_chunk_count(document_id) == 0
            ):
                self._populate_ready(document_id, user_id=user_id)
            return
        if not self._claim(document_id, from_status="PENDING", to_status="PROCESSING"):
            return
        self._db.commit()
        record_audit(
            self._db,
            action=events.KNOWLEDGE_DOCUMENT_STATUS_CHANGED,
            resource_type="knowledge_document",
            resource_id=str(document_id),
            organization_id=self._organization_id,
            user_id=None,
            details={
                "from": "PENDING",
                "to": "PROCESSING",
                "actor": "worker",
                "source_id": document.source_id,
            },
        )
        try:
            pipeline = self._run_pipeline(document)
            self._replace_chunks(document, pipeline, version=document.version)
            self._documents.mark_ready(
                document_id,
                content_hash=_hash_text(pipeline["content_text"]),
                char_count=len(pipeline["content_text"]),
                token_estimate=pipeline["token_estimate"],
                embed_model=self._embedder._model,
                embed_dimensions=self._embedder._dimensions,
            )
            self._db.commit()
            record_audit(
                self._db,
                action=events.KNOWLEDGE_DOCUMENT_STATUS_CHANGED,
                resource_type="knowledge_document",
                resource_id=str(document_id),
                organization_id=self._organization_id,
                user_id=None,
                details={
                    "from": "PROCESSING",
                    "to": "READY",
                    "actor": "worker",
                    "chunks": pipeline["chunk_count"],
                    "version": document.version,
                },
            )
        except Exception as exc:  # noqa: BLE001 - worker must not die silently
            self._fail(document_id, exc)

    def reindex_document(self, document_id: int, *, user_id: int | None = None) -> None:
        """Re-index an existing READY document (version+1, atomic replace)."""
        document = self._documents.get(document_id)
        if document is None:
            return
        if not self._claim(document_id, from_status="READY", to_status="REINDEXING"):
            # Concurrent re-index/delete: second is a no-op (§20).
            return
        self._db.commit()
        try:
            pipeline = self._run_pipeline(document)
            new_version = document.version + 1
            self._replace_chunks(document, pipeline, version=new_version)
            self._documents.bump_version(document_id, new_version)
            self._documents.mark_ready(
                document_id,
                content_hash=_hash_text(pipeline["content_text"]),
                char_count=len(pipeline["content_text"]),
                token_estimate=pipeline["token_estimate"],
                embed_model=self._embedder._model,
                embed_dimensions=self._embedder._dimensions,
            )
            self._db.commit()
            record_audit(
                self._db,
                action=events.KNOWLEDGE_DOCUMENT_REINDEXED,
                resource_type="knowledge_document",
                resource_id=str(document_id),
                organization_id=self._organization_id,
                user_id=user_id,
                details={
                    "from": "REINDEXING",
                    "to": "READY",
                    "version": new_version,
                    "chunks": pipeline["chunk_count"],
                    "actor": "worker",
                },
            )
        except Exception as exc:  # noqa: BLE001 - worker must not die silently
            self._fail_reindex(document_id, exc)

    # --- pipeline -----------------------------------------------------------
    def _run_pipeline(self, document: Any) -> dict[str, Any]:
        """parse -> clean -> chunk -> embed; returns the ready-to-store payload.

        Uploaded documents keep RAW bytes behind `storage_slot` — the pipeline
        reads them back, parses, cleans, chunks and embeds. Crawled pages store
        their already-parsed text in `content_text` (document_type='URL').
        """
        if document.document_type == "URL":
            raw_text = (document.content_text or "").strip()
            if not raw_text:
                raise EmptyContentError(
                    "Document has no stored text to ingest", code="ERR_EMPTY_CONTENT"
                )
            parsed = ParsedDocument(text=raw_text, title=document.title)
        else:
            raw_bytes = self._storage_for(document)
            if not raw_bytes:
                raise EmptyContentError(
                    "Document binary is missing from storage", code="ERR_STORAGE_MISSING"
                )
            parsed = parse_document(raw_bytes, document.document_type)
        parsed.require_content()
        cleaned = clean_text(parsed.text)
        chunks = chunk_text(cleaned)
        if not chunks:
            raise EmptyContentError(
                "Document produced no chunks", code="ERR_EMPTY_CONTENT"
            )
        embeddings = self._embedder.embed(
            organization_id=self._organization_id,
            texts=[c.content for c in chunks],
        )
        vectors = embeddings.vectors
        if len(vectors) != len(chunks):
            raise ParseError(
                "Embedding count mismatch", code="ERR_EMBED_COUNT_MISMATCH"
            )
        page_hints = _page_hints(parsed.text)
        return {
            "content_text": cleaned,
            "token_estimate": estimate_tokens(cleaned),
            "chunk_count": len(chunks),
            "chunks": chunks,
            "vectors": vectors,
            "page_hints": page_hints,
        }

    def _storage_for(self, document: Any) -> bytes | None:
        """Read the raw binary for an uploaded document from its storage slot."""
        slot = document.storage_slot
        if not slot:
            return None
        from app.modules.knowledge.storage import get_storage_service

        try:
            return get_storage_service().retrieve(slot)
        except ValueError:
            return None

    def _replace_chunks(self, document: Any, pipeline: dict[str, Any], *, version: int) -> None:
        """Write the new chunk set atomically with the old set.

        Called inside the SAME transaction as `mark_ready`: old ACTIVE chunks
        are SUPERSEDED and the new ACTIVE chunks inserted; the partial unique
        index on ACTIVE means positions can be reused only after the old rows
        leave ACTIVE — which happens in this same statement batch (§20/§21).
        """

        # 1. Suspend the previous ACTIVE set (retained for audit/rollback).
        self._documents.supersede_chunks(document.id)
        # 2. Insert the new ACTIVE set with the incoming version.
        chunks = pipeline["chunks"]
        vectors = pipeline["vectors"]
        for chunk, vector in zip(chunks, vectors, strict=True):
            meta: dict[str, Any] = {
                "source_id": document.source_id,
                "doc_id": document.id,
                "version": version,
                "position": chunk.position,
            }
            if chunk.metadata:
                meta.update(chunk.metadata)
            page = self._pipeline_page(document, chunk, pipeline)
            if page is not None:
                meta["page"] = page
            self._documents.insert_chunk(
                document_id=document.id,
                position=chunk.position,
                content=chunk.content,
                token_count=chunk.token_count,
                embedding=vector,
                metadata_=meta,
            )

    @staticmethod
    def _pipeline_page(document: Any, chunk: Any, pipeline: dict[str, Any]) -> int | None:
        """Attach a page hint for the chunk when the source carries pages."""
        # Page markers live in the raw parsed text; the clean pipeline drops
        # them. Store the first page boundary found at-or-before this chunk's
        # start position (approximation). Kept simple + deterministic.
        position_chars = sum(len(c.content) for c in pipeline["chunks"][: chunk.position - 1])
        page = 1
        for marker_pos, page_no in pipeline["page_hints"]:
            if marker_pos <= position_chars:
                page = page_no
        return page

    # --- CAS helpers ---------------------------------------------------------
    def _populate_ready(self, document_id: int, *, user_id: int | None = None) -> None:
        """First-time chunk population of a READY row (current version, no bump).

        A READY document with zero ACTIVE chunks (e.g. a row provisioned/cloned
        into READY) needs its initial chunk set written at the CURRENT version —
        semantically a first ingest, not a re-index (§6/§20). Failure returns
        the row to FAILED like any ingest (never a silent partial READY).
        """
        if not self._claim(document_id, from_status="READY", to_status="REINDEXING"):
            return
        self._db.commit()
        document = self._documents.get(document_id)
        if document is None:
            return
        try:
            pipeline = self._run_pipeline(document)
            self._replace_chunks(document, pipeline, version=document.version)
            self._documents.mark_ready(
                document_id,
                content_hash=_hash_text(pipeline["content_text"]),
                char_count=len(pipeline["content_text"]),
                token_estimate=pipeline["token_estimate"],
                embed_model=self._embedder._model,
                embed_dimensions=self._embedder._dimensions,
            )
            self._db.commit()
            record_audit(
                self._db,
                action=events.KNOWLEDGE_DOCUMENT_STATUS_CHANGED,
                resource_type="knowledge_document",
                resource_id=str(document_id),
                organization_id=self._organization_id,
                user_id=user_id,
                details={
                    "from": "REINDEXING",
                    "to": "READY",
                    "actor": "worker",
                    "chunks": pipeline["chunk_count"],
                    "version": document.version,
                    "populated": True,
                },
            )
        except Exception as exc:  # noqa: BLE001 - worker must not die silently
            self._db.rollback()
            self._documents.mark_failed(
                document_id, code=_safe_code(exc), message=str(exc)[:2_000]
            )
            self._db.commit()

    def _claim(self, document_id: int, *, from_status: str, to_status: str) -> bool:
        # Validation only: an illegal (from,to) pair raises before any write.
        transition_document(from_status, "claim" if to_status == "PROCESSING" else "reindex_claim")
        return self._documents.claim(
            document_id,
            from_status=from_status,
            to_status=to_status,
        )

    def _fail(self, document_id: int, exc: Exception) -> None:
        """Mark a PENDING/PROCESSING doc FAILED with a typed error (never crash)."""
        self._db.rollback()
        document = self._documents.get(document_id)
        if document is None:
            return
        self._documents.mark_failed(
            document_id, code=_safe_code(exc), message=str(exc)[:2_000]
        )
        self._db.commit()
        record_audit(
            self._db,
            action=events.KNOWLEDGE_DOCUMENT_STATUS_CHANGED,
            resource_type="knowledge_document",
            resource_id=str(document_id),
            organization_id=self._organization_id,
            user_id=None,
            outcome="failed",
            details={
                "from": document.ingestion_status,
                "to": "FAILED",
                "actor": "worker",
                "error_code": _safe_code(exc),
            },
        )
        logger.warning(
            "knowledge.ingest.failed",
            extra={
                "organization_id": self._organization_id,
                "document_id": document_id,
                "error_code": _safe_code(exc),
            },
        )

    def _fail_reindex(self, document_id: int, exc: Exception) -> None:
        """Re-index failure: restore READY (old set retained) — never crash.

        The failed replace transaction rolled back, so the previous ACTIVE set
        is intact; REINDEXING -> READY is written via a CAS update so the
        lifecycle never stalls in REINDEXING waiting for the reconcile sweep.
        """
        self._db.rollback()
        document = self._documents.get(document_id)
        if document is None:
            return
        if document.ingestion_status == "REINDEXING":
            # CAS REINDEXING -> READY; the state machine approves the action
            # and the repository performs the conditional write.
            transition_document("REINDEXING", "resume_ready")
            self._documents.resume_ready(document_id)
            self._db.commit()
        record_audit(
            self._db,
            action=events.KNOWLEDGE_DOCUMENT_STATUS_CHANGED,
            resource_type="knowledge_document",
            resource_id=str(document_id),
            organization_id=self._organization_id,
            user_id=None,
            outcome="failed",
            details={
                "from": "REINDEXING",
                "to": "READY",
                "actor": "worker",
                "error_code": _safe_code(exc),
            },
        )
        logger.warning(
            "knowledge.reindex.failed",
            extra={
                "organization_id": self._organization_id,
                "document_id": document_id,
                "error_code": _safe_code(exc),
            },
        )


def _safe_code(exc: Exception) -> str:
    if isinstance(exc, (ParseError, EmptyContentError, ChunkBudgetError, IngestStateError)):
        return exc.code  # type: ignore[attr-defined]
    return "ERR_INGEST_UNKNOWN"


def _page_hints(raw_text: str) -> list[tuple[int, int]]:
    """Extract (char_offset, page) markers from `[Page N]` separators."""
    hints: list[tuple[int, int]] = []
    for match in _PAGE_RE.finditer(raw_text):
        hints.append((match.start(), int(match.group(1))))
    return hints


__all__ = ["IngestionService"]
