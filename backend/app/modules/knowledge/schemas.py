"""Typed request/response schemas for the Knowledge API (Phase 6 §17).

Typed pydantic models keep the contract explicit and validate before any service
call. Controlled values come from `app/models/constants.py` so the API and DB
CHECKs share one source of truth.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.constants import (
    KNOWLEDGE_DOCUMENT_TYPES,
    KNOWLEDGE_INGESTION_STATUSES,
    KNOWLEDGE_SOURCE_STATUSES,
    KNOWLEDGE_SOURCE_TYPES,
    MAX_CRAWL_DEPTH,
    MAX_CRAWL_PAGES,
)


def _validate_crawl_config(value: dict[str, Any] | None) -> dict[str, Any] | None:
    """Bound client-supplied crawl knobs so they can only tighten the crawler's
    hard caps (25 pages / depth 2 / rate floor), never lift them (P6-R1)."""
    if not value:
        return value
    max_pages = value.get("max_pages")
    if max_pages is not None and (max_pages < 1 or max_pages > MAX_CRAWL_PAGES):
        raise ValueError(f"max_pages must be 1..{MAX_CRAWL_PAGES}")
    depth = value.get("depth")
    if depth is not None and (depth < 0 or depth > MAX_CRAWL_DEPTH):
        raise ValueError(f"depth must be 0..{MAX_CRAWL_DEPTH}")
    rate_limit = value.get("rate_limit_seconds")
    if rate_limit is not None and (not isinstance(rate_limit, int | float) or rate_limit < 0):
        raise ValueError("rate_limit_seconds must be >= 0")
    return value


# --- sources -----------------------------------------------------------------
class SourceCreate(BaseModel):
    source_type: Literal["WEBSITE", "UPLOAD"]
    name: str = Field(min_length=1, max_length=255)
    url: str | None = Field(default=None, max_length=2048)
    description: str | None = Field(default=None, max_length=10_000)
    crawl_config: dict[str, Any] | None = Field(default=None)
    metadata: dict[str, Any] | None = Field(default=None)

    @field_validator("url")
    @classmethod
    def _url_scheme(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("url must start with http:// or https://")
        return value

    @field_validator("crawl_config")
    @classmethod
    def _crawl_config(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _validate_crawl_config(value)


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10_000)
    crawl_config: dict[str, Any] | None = Field(default=None)
    metadata: dict[str, Any] | None = Field(default=None)

    @field_validator("crawl_config")
    @classmethod
    def _crawl_config(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _validate_crawl_config(value)


class SourceStatusAction(BaseModel):
    action: Literal["activate", "disable", "archive"]


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_type: str
    name: str
    status: str
    url: str | None
    description: str | None
    crawl_config: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
    last_ingested_at: datetime | None


class SourceDetail(SourceRead):
    document_count: int = 0
    ready_chunk_count: int = 0


# --- documents ---------------------------------------------------------------
class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: int
    document_type: str
    title: str
    path: str
    ingestion_status: str
    ingestion_error: dict[str, Any] | None
    version: int
    content_hash: str | None
    char_count: int | None
    token_estimate: int | None
    source_url: str | None
    embed_model: str | None
    embed_dimensions: int | None
    indexed_at: datetime | None
    created_at: datetime


class DocumentDetail(DocumentRead):
    content_preview: str = ""


class UploadResponse(BaseModel):
    document_ids: list[int]
    accepted: int
    rejected: list[dict[str, Any]]


class CrawlResponse(BaseModel):
    source_id: int
    job: str = "knowledge.crawl"


class ReindexResponse(BaseModel):
    document_id: int
    ingestion_status: str


class DeleteResponse(BaseModel):
    deleted: int


# --- retrieval ---------------------------------------------------------------
class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=10_000)
    k: int = Field(default=5, ge=1, le=50)
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    source_id: int | None = Field(default=None)
    document_id: int | None = Field(default=None)
    embed_model: str | None = Field(default=None)


class Citation(BaseModel):
    source_id: int
    source_name: str | None
    document_id: int
    document_title: str | None
    document_type: str | None
    url: str | None
    position: int
    page: int | None
    heading: str | None
    version: int | None
    score: float


class RetrievedResult(BaseModel):
    chunk_id: int
    content: str
    citation: Citation


class RetrieveResponse(BaseModel):
    query: str
    results: list[RetrievedResult]
    total_estimate: int
    model: str
    dimensions: int


def validate_document_type(value: str) -> None:
    if value not in KNOWLEDGE_DOCUMENT_TYPES:
        raise ValueError(f"Unsupported document type: {value}")


def validate_ingestion_status(value: str) -> None:
    if value not in KNOWLEDGE_INGESTION_STATUSES:
        raise ValueError(f"Unknown ingestion status: {value}")


def validate_source_status(value: str) -> None:
    if value not in KNOWLEDGE_SOURCE_STATUSES:
        raise ValueError(f"Unknown source status: {value}")


def validate_source_type(value: str) -> None:
    if value not in KNOWLEDGE_SOURCE_TYPES:
        raise ValueError(f"Unknown source type: {value}")


__all__ = [
    "Citation",
    "CrawlResponse",
    "DeleteResponse",
    "DocumentDetail",
    "DocumentRead",
    "ReindexResponse",
    "RetrievedResult",
    "RetrieveRequest",
    "RetrieveResponse",
    "SourceCreate",
    "SourceDetail",
    "SourceRead",
    "SourceStatusAction",
    "SourceUpdate",
    "UploadResponse",
]
