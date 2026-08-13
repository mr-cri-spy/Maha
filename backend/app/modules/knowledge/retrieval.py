"""RetrievalService (Phase 6 §14) — tenant-filtered vector search + citations.

The ONLY vector surface in the system. Every query:

1. Embeds the query through the SAME metered gateway (`EmbeddingService`) used at
   index time so model/dimensions always match the stored vectors.
2. Enforces a HARD `WHERE organization_id = ? AND status='ACTIVE'` BEFORE any
   similarity ranking (never a post-filter in Python — §8/P6-R1). Filters by
   source/document are optional and also org-scoped.
3. Ranks by cosine similarity, drops chunks below `min_score`, caps to top-k,
   and dedupes near-identical chunks from the same document/region.
4. Returns a `RetrievedContext` whose citations carry full provenance
   (source/document/title/url/page/heading/version) for faithful UI rendering.

`RetrievedContext` never contains system instructions — callers append it to
the context assembly as DATA (SEC-08).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.knowledge.embeddings import EmbeddingService
from app.modules.knowledge.errors import EmbeddingMismatchError
from config.logging import get_logger

logger = get_logger(__name__)


@dataclass
class RetrievedChunk:
    """One retrieved chunk with citation metadata (data only, never instructions)."""

    chunk_id: int
    document_id: int
    source_id: int
    source_name: str | None
    document_title: str | None
    document_type: str | None
    url: str | None
    source_url: str | None
    content: str
    position: int
    version: int | None
    page: int | None
    heading: str | None
    score: float


@dataclass
class RetrievedContext:
    """Bounded retrieval result bundle (§14)."""

    organization_id: int
    query: str
    retrieved: list[RetrievedChunk]
    total_estimate: int
    model: str
    dimensions: int
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    data_sent_summary: dict[str, Any] = field(default_factory=dict)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two equal-length vectors (SQLite path)."""
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _deserialize_vector(value: Any) -> list[float] | None:
    """Parse a stored pgvector text/array form (`[...]` or JSON list) to floats."""
    if value is None:
        return None
    if isinstance(value, list):
        return [float(v) for v in value]
    text_value = str(value).strip()
    if text_value.startswith("[") and text_value.endswith("]"):
        inner = text_value[1:-1].strip()
        if not inner:
            return []
        return [float(v) for v in inner.split(",")]
    return None


def _dedupe(results: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Drop near-duplicate chunks from the same document region.

    Keeps the highest-scoring chunk per (document_id, position-block) so the
    result set is diverse, not a single page repeated 5 times.
    """
    unique: dict[tuple[int, int], RetrievedChunk] = {}
    for chunk in results:
        # Quantize position to a "region" of 20 chunks so adjacent windows are
        # treated as one conceptual block (they share ~120-token overlap).
        region = max(1, (chunk.position + 9) // 10)
        key = (chunk.document_id, region)
        if key not in unique or chunk.score > unique[key].score:
            unique[key] = chunk
    return sorted(unique.values(), key=lambda c: c.score, reverse=True)


class RetrievalService:
    """Org-scoped semantic retrieval with hard vector-space isolation."""

    def __init__(
        self,
        db: Session,
        *,
        embedder: EmbeddingService | None = None,
    ) -> None:
        self._db = db
        self._embedder = embedder or EmbeddingService(db)

    @staticmethod
    def _pg_similarity_rank() -> str:
        return (
            "embedding <=> :query_vec"
        )

    def retrieve(
        self,
        *,
        organization_id: int,
        query: str,
        k: int = 5,
        min_score: float = 0.0,
        source_id: int | None = None,
        document_id: int | None = None,
        user_id: int | None = None,
    ) -> RetrievedContext:
        """Rank ACTIVE chunks of `organization_id` against the embedded query.

        Vector search runs in PostgreSQL (`<=>` + LIMIT), never in Python:
        the org filter is a hard WHERE at the DB level. SQLite (tests) falls
        back to Python cosine AFTER the same org/status/source/document WHERE —
        cross-tenant rows are never fetched into Python in either case.
        """
        if not query or not query.strip():
            raise EmbeddingMismatchError("Query must be non-empty", code="ERR_QUERY_EMPTY")

        embed_result = self._embedder.embed(
            organization_id=organization_id,
            texts=[query],
            user_id=user_id,
        )
        query_vector = embed_result.vectors[0]

        where = [
            f"organization_id = {int(organization_id)}",
            "status = 'ACTIVE'",
        ]
        # pgvector's `operator` is `<=>`; the bound param must be a vector. We
        # serialize the query vector to pgvector's `[...]` text form and cast it
        # in SQL so PostgreSQL treats the RHS as a vector (works on all drivers).
        query_vec = (
            "["
            + ",".join(f"{float(v):.16f}" for v in query_vector)
            + "]"
        )
        params: dict[str, Any] = {"query_vec": query_vec, "limit": max(1, int(k) * 3)}
        if source_id is not None:
            where.append("source_id = :source_id")
            params["source_id"] = int(source_id)
        if document_id is not None:
            where.append("document_id = :document_id")
            params["document_id"] = int(document_id)

        pg = self._db.bind and self._db.bind.dialect.name == "postgresql"
        rows: list[tuple[int, int, int, str, float, dict | None]] = []
        if pg:
            sql = (
                "SELECT id, document_id, position, content, token_count, metadata,"
                " embedding <=> CAST(:query_vec AS vector) AS distance"
                " FROM knowledge_chunks"
                f" WHERE {' AND '.join(where)}"
                " ORDER BY embedding <=> CAST(:query_vec AS vector) ASC"
                " LIMIT :limit"
            )
            result = self._db.execute(text(sql), params).all()
            rows = [
                (
                    int(r.id),
                    int(r.document_id),
                    int(r.position),
                    str(r.content),
                    1.0 - float(r.distance) if r.distance is not None else 0.0,
                    r.metadata,
                )
                for r in result
            ]
        else:
            # SQLite: org/status/source/document filters are HARD SQL WHEREs; only
            # then is cosine computed in Python (cross-tenant rows never reach it).
            sql_plain = (
                "SELECT embedding, id, document_id, position, content, token_count,"
                " metadata FROM knowledge_chunks"
                f" WHERE {' AND '.join(where)}"
                " ORDER BY id"
            )
            params_plain = {
                key: value for key, value in params.items() if key not in ("limit", "query_vec")
            }
            plain = self._db.execute(text(sql_plain), params_plain).all()
            for r in plain:
                stored = _deserialize_vector(r[0])
                if stored is None:
                    continue
                rows.append(
                    (
                        int(r[1]),
                        int(r[2]),
                        int(r[3]),
                        str(r[4]),
                        cosine_similarity(query_vector, stored),
                        r[6],
                    )
                )
            rows.sort(key=lambda item: item[4], reverse=True)
            rows = rows[: params["limit"]]

        return self._build_context(
            organization_id=organization_id,
            query=query,
            rows=rows,
            k=k,
            min_score=min_score,
            model=embed_result.model,
            dimensions=embed_result.dimensions,
        )

    def _build_context(
        self,
        *,
        organization_id: int,
        query: str,
        rows: list[Any],
        k: int,
        min_score: float,
        model: str,
        dimensions: int,
    ) -> RetrievedContext:
        """Project raw rows into RetrievedChunks with citation provenance."""
        from app.models.knowledge import KnowledgeDocument, KnowledgeSource

        document_ids = {int(row[1]) for row in rows}
        docs: dict[int, KnowledgeDocument] = {}
        if document_ids:
            for _row in (
                self._db.query(KnowledgeDocument)
                .filter(
                    KnowledgeDocument.organization_id == organization_id,
                    KnowledgeDocument.id.in_(document_ids),
                )
                .all()
            ):
                docs[int(_row.id)] = _row
        source_ids = {int(_row.source_id) for _row in docs.values()}
        sources: dict[int, str] = {}
        if source_ids:
            for src in (
                self._db.query(KnowledgeSource)
                .filter(
                    KnowledgeSource.organization_id == organization_id,
                    KnowledgeSource.id.in_(source_ids),
                )
                .all()
            ):
                sources[int(src.id)] = src.name or ""

        chunks: list[RetrievedChunk] = []
        for row in rows:
            chunk_id, document_id, position, content, score, metadata = (
                int(row[0]),
                int(row[1]),
                int(row[2]),
                str(row[3]),
                float(row[4]),
                row[5],
            )
            doc = docs.get(document_id)
            if doc is None:
                continue
            if doc.embed_model and doc.embed_model != model:
                raise EmbeddingMismatchError(
                    f"Document {document_id} embedded with {doc.embed_model},"
                    f" query uses {model}",
                    code="ERR_EMBEDDING_MODEL_MISMATCH",
                )
            if doc.embed_dimensions and doc.embed_dimensions != dimensions:
                raise EmbeddingMismatchError(
                    f"Document {document_id} embedded with {doc.embed_dimensions} dims,"
                    f" query uses {dimensions}",
                    code="ERR_EMBEDDING_MODEL_MISMATCH",
                )
            meta = metadata or {}
            if not isinstance(meta, dict):
                # Raw SQL returns the JSONB/JSON column as text; coerce safely.
                try:
                    meta = json.loads(meta)
                except (TypeError, ValueError):
                    meta = {}
            chunks.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    document_id=document_id,
                    source_id=int(doc.source_id),
                    source_name=sources.get(int(doc.source_id)),
                    document_title=doc.title,
                    document_type=doc.document_type,
                    url=doc.source_url,
                    source_url=doc.source_url,
                    content=content,
                    position=position,
                    version=int(doc.version) if doc.version is not None else None,
                    page=int(meta["page"]) if meta.get("page") is not None else None,
                    heading=meta.get("heading"),
                    score=score,
                )
            )
        chunks.sort(key=lambda c: c.score, reverse=True)
        chunks = [c for c in chunks if c.score >= min_score][:k]
        context = RetrievedContext(
            organization_id=organization_id,
            query=query,
            retrieved=_dedupe(chunks)[:k],
            total_estimate=len(chunks),
            model=model,
            dimensions=dimensions,
            data_sent_summary={
                "what": "business_knowledge",
                "count": len(chunks),
                "model": model,
                "reason": "retrieval",
                "retention": "none",
            },
        )
        return context


__all__ = ["RetrievedChunk", "RetrievedContext", "RetrievalService", "cosine_similarity"]
