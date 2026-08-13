"""Knowledge Engine API router (Phase 6 §17).

All endpoints org-scoped under `/organizations/{organization_id}/knowledge`;
reads are VIEWER+, every mutation is MANAGER+ (RBAC ladder from `auth/deps.py`).
The router is a thin transport: it resolves the tenant + role, delegates to
`KnowledgeService`, and NEVER sets status directly — lifecycle transitions go
through `knowledge/state`. Cross-tenant lookups surface as 404 (never 403).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Query, Request, UploadFile

from app.modules.auth.deps import DBDep, ManagerScoped, ViewerScoped
from app.modules.knowledge.errors import UploadValidationError
from app.modules.knowledge.schemas import (
    CrawlResponse,
    DeleteResponse,
    DocumentDetail,
    DocumentRead,
    ReindexResponse,
    RetrieveRequest,
    RetrieveResponse,
    SourceCreate,
    SourceDetail,
    SourceRead,
    SourceStatusAction,
    SourceUpdate,
    UploadResponse,
)
from app.modules.knowledge.service import KnowledgeService, preview_text

router = APIRouter(prefix="/organizations/{organization_id}/knowledge", tags=["knowledge"])


@router.post("/sources", response_model=SourceRead, status_code=201)
def create_source(
    payload: SourceCreate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Create a source (WEBSITE/UPLOAD; lifecycle status DRAFT)."""
    service = KnowledgeService(db, context.organization_id)
    return service.create_source(
        source_type=payload.source_type,
        name=payload.name,
        url=payload.url,
        description=payload.description,
        crawl_config=payload.crawl_config,
        metadata=payload.metadata,
        created_by_user_id=context.user_id,
    )


@router.get("/sources", response_model=list[SourceRead])
def list_sources(
    db: DBDep,
    context: ViewerScoped,
    source_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> object:
    """List sources (filter source_type / status)."""
    return KnowledgeService(db, context.organization_id).list_sources(
        source_type=source_type, status=status
    )


@router.get("/sources/{source_id}", response_model=SourceDetail)
def get_source(source_id: int, db: DBDep, context: ViewerScoped) -> object:
    """Source detail + document/chunk counts + status."""
    service = KnowledgeService(db, context.organization_id)
    source, counts = service.source_detail(source_id)
    return SourceDetail(
        **SourceRead.model_validate(source).model_dump(),
        document_count=counts["documents"],
        ready_chunk_count=counts["ready_chunks"],
    )


@router.patch("/sources/{source_id}", response_model=SourceRead)
def update_source(
    source_id: int,
    payload: SourceUpdate,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Update name/description/crawl_config/metadata."""
    data = payload.model_dump(exclude_unset=True)
    return KnowledgeService(db, context.organization_id).update_source(
        source_id, data=data, acting_user_id=context.user_id
    )


@router.post("/sources/{source_id}/status", response_model=SourceRead)
def source_status(
    source_id: int,
    payload: SourceStatusAction,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Lifecycle transition: activate / disable / archive (state-machine-gated)."""
    return KnowledgeService(db, context.organization_id).source_status(
        source_id, action=payload.action, acting_user_id=context.user_id
    )


@router.post("/sources/{source_id}/crawl", response_model=CrawlResponse)
def crawl_source(
    source_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Enqueue background crawl for a WEBSITE source."""
    source = KnowledgeService(db, context.organization_id).trigger_crawl(
        source_id, acting_user_id=context.user_id
    )
    return CrawlResponse(source_id=source.id)


@router.delete("/sources/{source_id}", response_model=DeleteResponse)
def delete_source(
    source_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Cascade delete source + documents + chunks (audited)."""
    deleted = KnowledgeService(db, context.organization_id).delete_source(
        source_id, acting_user_id=context.user_id
    )
    return DeleteResponse(deleted=deleted)


@router.post("/sources/{source_id}/documents/upload", response_model=UploadResponse)
async def upload_documents(
    source_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
    files: Annotated[list[UploadFile], File()],
) -> object:
    """Upload one or more files: validate, store, create PENDING docs, enqueue."""
    if not files:
        raise UploadValidationError("No files provided", code="ERR_UPLOAD_NO_FILES")
    payloads: list[tuple[str, bytes, str | None]] = []
    for file in files:
        data = await file.read()
        payloads.append((file.filename or "upload.bin", data, file.content_type))
    accepted, rejected = KnowledgeService(db, context.organization_id).upload(
        source_id=source_id,
        files=payloads,
        requested_by_user_id=context.user_id,
    )
    return UploadResponse(
        document_ids=accepted, accepted=len(accepted), rejected=rejected
    )


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(
    db: DBDep,
    context: ViewerScoped,
    source_id: int | None = Query(default=None),
    ingestion_status: str | None = Query(default=None),
) -> object:
    """List documents (filter source_id / ingestion_status)."""
    return KnowledgeService(db, context.organization_id).list_documents(
        source_id=source_id, ingestion_status=ingestion_status
    )


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: int, db: DBDep, context: ViewerScoped) -> object:
    """Document detail + bounded content preview (never raw/full)."""
    service = KnowledgeService(db, context.organization_id)
    document = service.get_document(document_id)
    return DocumentDetail(
        **DocumentRead.model_validate(document).model_dump(),
        content_preview=preview_text(document.content_text),
    )


@router.post("/documents/{document_id}/reindex", response_model=ReindexResponse)
def reindex_document(
    document_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Re-run the pipeline (version+1; atomic replace; idempotent)."""
    document = KnowledgeService(db, context.organization_id).reindex(
        document_id, acting_user_id=context.user_id
    )
    return ReindexResponse(
        document_id=document.id, ingestion_status=document.ingestion_status
    )


@router.delete("/documents/{document_id}", response_model=DeleteResponse)
def delete_document(
    document_id: int,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Cooperative delete of a document + its chunks (audited)."""
    deleted = KnowledgeService(db, context.organization_id).delete_document(
        document_id, acting_user_id=context.user_id
    )
    return DeleteResponse(deleted=deleted)


@router.post("/retrieve", response_model=RetrieveResponse)
def retrieve(
    payload: RetrieveRequest,
    request: Request,
    db: DBDep,
    context: ManagerScoped,
) -> object:
    """Search-query retrieval (body form)."""
    return KnowledgeService(db, context.organization_id).retrieve(
        payload, user_id=context.user_id
    )


@router.get("/retrieve", response_model=RetrieveResponse)
def retrieve_get(
    db: DBDep,
    context: ViewerScoped,
    query: str = Query(min_length=1, max_length=10_000),
    k: int = Query(default=5, ge=1, le=50),
    min_score: float = Query(default=0.0, ge=-1.0, le=1.0),
    source_id: int | None = Query(default=None),
    document_id: int | None = Query(default=None),
) -> object:
    """Viewer-accessible retrieval (LOW-risk read per MCP §4/§5)."""
    from app.modules.knowledge.schemas import RetrieveRequest

    return KnowledgeService(db, context.organization_id).retrieve(
        RetrieveRequest(
            query=query,
            k=k,
            min_score=min_score,
            source_id=source_id,
            document_id=document_id,
        ),
        user_id=context.user_id,
    )


__all__ = ["router"]
