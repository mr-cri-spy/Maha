"""Knowledge module — Business Knowledge Engine (Phase 6).

Typed error taxonomy for ingestion, parsing, uploads, retrieval, and lifecycle
states. Every failure carries a stable machine code and an http_status so the
router maps it without leaking internals (UIUX-18 safe error ids).
"""

from __future__ import annotations

from typing import Any


class KnowledgeError(Exception):
    """Base class for all knowledge module errors."""

    code: str = "KNOWLEDGE_ERROR"
    http_status: int = 400

    def __init__(self, message: str, *, code: str | None = None) -> None:
        if code is not None:
            self.code = code
        super().__init__(message)
        self.message = message

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message}


class SourceValidationError(KnowledgeError):
    """A source create/update/status payload is invalid."""

    code = "ERR_SOURCE_INVALID"
    http_status = 400


class SourceStateError(KnowledgeError):
    """An illegal source lifecycle transition was attempted."""

    code = "ERR_SOURCE_STATE"
    http_status = 409


class IngestStateError(KnowledgeError):
    """A document ingestion job hit an illegal status transition."""

    code = "ERR_INGEST_STATE"
    http_status = 409


class UploadValidationError(KnowledgeError):
    """An upload failed server-side validation (size/type/extension/magic)."""

    code = "ERR_UPLOAD_INVALID"
    http_status = 400


class ParseError(KnowledgeError):
    """A supported file could not be parsed (typed by code)."""

    code = "ERR_PARSE"
    http_status = 422


class EmptyContentError(ParseError):
    """Parsed + cleaned text is empty; a document must have retrievable content."""

    code = "ERR_EMPTY_CONTENT"


class ChunkBudgetError(KnowledgeError):
    """A document exceeds per-document chunk/token budgets (SEC-11)."""

    code = "ERR_TOO_MANY_CHUNKS"
    http_status = 422


class EmbeddingMismatchError(KnowledgeError):
    """Retrieval/embedding model or dimension does not match stored vectors."""

    code = "ERR_EMBEDDING_MODEL_MISMATCH"
    http_status = 409


class CrawlError(KnowledgeError):
    """A website crawl failed at the source or page level."""

    code = "ERR_CRAWL"
    http_status = 502


class StorageError(KnowledgeError):
    """The storage layer could not store/read a document binary."""

    code = "ERR_STORAGE"
    http_status = 500


__all__ = [
    "ChunkBudgetError",
    "CrawlError",
    "EmbeddingMismatchError",
    "EmptyContentError",
    "IngestStateError",
    "KnowledgeError",
    "ParseError",
    "SourceStateError",
    "SourceValidationError",
    "StorageError",
    "UploadValidationError",
]
