"""Shared Phase 6 helpers: knowledge-plane seeding + a fake embedding provider.

Follows the `phase3_helpers`/`phase5_helpers` pattern: minimal scaffolding
(org + owner/manager/viewer) plus deterministic builders for the knowledge
tables (source/document/chunk) and a gateway whose fake adapter serves the
dedicated `fake-embedding` model, so the parse->clean->chunk->embed->retrieve
pipeline runs end-to-end without a network or a real provider key.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk, KnowledgeDocument, KnowledgeSource
from app.modules.ai.gateway import AIGateway
from app.modules.ai.providers.base import ProviderAdapter, ProviderResult, ProviderUsage
from tests.phase3_helpers import add_member, create_org, provision_user

OWNER = "ph6owner"
MANAGER = "ph6mgr"
VIEWER = "ph6view"
OTHER = "ph6other"


def provision_phase6(
    client: TestClient,
    auth_header: Any,
    db: Session,
    *,
    org_slug: str = "phase6-org",
    other_slug: str = "phase6-other",
) -> dict[str, Any]:
    """Seed owner/manager/viewer users, an org, and a foreign org."""
    provision_user(db, OWNER, f"{OWNER}@example.com")
    org = create_org(client, auth_header, sub=OWNER, slug=org_slug, name="Phase6 Org")
    for sub, role in ((MANAGER, "MANAGER"), (VIEWER, "VIEWER")):
        user = provision_user(db, sub, f"{sub}@example.com")
        add_member(db, organization_id=org["id"], user=user, role=role)
    provision_user(db, OTHER, f"{OTHER}@example.com")
    other_org = create_org(client, auth_header, sub=OTHER, slug=other_slug, name="Other Org")
    return {"org": org, "other_org": other_org, "owner_id": org["id"]}


def create_source(
    client: TestClient,
    auth_header: Any,
    *,
    organization_id: int,
    sub: str = OWNER,
    **overrides: Any,
) -> dict[str, Any]:
    payload = {
        "source_type": "UPLOAD",
        "name": "Handbook",
        "description": None,
        "crawl_config": None,
        **overrides,
    }
    resp = client.post(
        f"/api/v1/organizations/{organization_id}/knowledge/sources",
        json=payload,
        headers=auth_header(sub),
    )
    assert resp.status_code == 201, resp.text
    return dict(resp.json())


def seed_source(db: Session, *, organization_id: int, **overrides: Any) -> KnowledgeSource:
    source = KnowledgeSource(
        organization_id=organization_id,
        source_type=overrides.get("source_type", "UPLOAD"),
        name=overrides.get("name", "Seeded source"),
        status=overrides.get("status", "ACTIVE"),
        url=overrides.get("url"),
        description=overrides.get("description"),
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return source


def seed_document(
    db: Session,
    *,
    organization_id: int,
    source_id: int,
    **overrides: Any,
) -> KnowledgeDocument:
    document = KnowledgeDocument(
        organization_id=organization_id,
        source_id=source_id,
        document_type=overrides.get("document_type", "TXT"),
        title=overrides.get("title", "document.txt"),
        path=overrides.get("path", "document.txt"),
        ingestion_status=overrides.get("ingestion_status", "PENDING"),
        version=overrides.get("version", 1),
        content_text=overrides.get("content_text", ""),
        content_hash=overrides.get("content_hash"),
        storage_slot=overrides.get("storage_slot"),
        embed_model=overrides.get("embed_model"),
        embed_dimensions=overrides.get("embed_dimensions"),
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def seed_chunk(
    db: Session,
    *,
    organization_id: int,
    document_id: int,
    position: int,
    content: str,
    embedding: list[float] | None = None,
    **overrides: Any,
) -> KnowledgeChunk:
    chunk = KnowledgeChunk(
        organization_id=organization_id,
        document_id=document_id,
        position=position,
        content=content,
        token_count=overrides.get("token_count", max(1, len(content) // 4)),
        embedding=embedding or [0.0] * 1536,
        status=overrides.get("status", "ACTIVE"),
    )
    db.add(chunk)
    db.commit()
    db.refresh(chunk)
    return chunk


def _sha_vector(text: str, dimensions: int = 1536) -> list[float]:
    """Deterministic bag-of-tokens pseudo-vector (mirrors `FakeAdapter` semantics).

    Each lower-cased, non-alphanumeric-stripped token contributes to a fixed
    hash bucket so texts that SHARE words land close in cosine space — the
    retrieval tests depend on the top match being the document that contains
    the query terms, not on raw full-text hashing (which is distance-agnostic).
    """
    import re

    vector = [0.0] * dimensions
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        bucket = int(hashlib.sha256(token.encode("utf-8")).hexdigest(), 16) % dimensions
        vector[bucket] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def seed_ready_document(
    db: Session,
    *,
    organization_id: int,
    source_id: int,
    title: str = "product.txt",
    text: str = "Our flagship product pricing starts at $49 per month.",
    embed_model: str = "fake-embedding",
    embed_dimensions: int = 1536,
) -> tuple[KnowledgeDocument, list[KnowledgeChunk]]:
    """Create a READY document with one ACTIVE chunk (bypasses the pipeline)."""
    document = seed_document(
        db,
        organization_id=organization_id,
        source_id=source_id,
        title=title,
        path=title,
        ingestion_status="READY",
        content_text=text,
        embed_model=embed_model,
        embed_dimensions=embed_dimensions,
    )
    chunk = seed_chunk(
        db,
        organization_id=organization_id,
        document_id=document.id,
        position=1,
        content=text,
        embedding=_sha_vector(text, embed_dimensions),
    )
    return document, [chunk]


class EmbedAdapter(ProviderAdapter):
    """Fake adapter that embeds with deterministic hash vectors.

    Only `fake-embedding` embeds; other models raise the Phase 4 "not
    implemented" contract (a generator model does not embed).
    """

    provider_name = "fake"

    def __init__(self) -> None:
        self.embed_calls = 0

    def generate(
        self,
        *,
        model: str,
        system: str,
        messages: list[Any],
        temperature: float,
        max_tokens: int,
        timeout_seconds: int,
    ) -> ProviderResult:
        return ProviderResult(
            text="echo",
            usage=ProviderUsage(input_tokens=1, output_tokens=1, total_tokens=2, latency_ms=1),
            provider="fake",
            model=model,
        )

    def embed(
        self,
        *,
        model: str,
        texts: list[str],
        timeout_seconds: int,
    ) -> list[list[float]]:
        if model != "fake-embedding":
            from app.modules.ai.errors import AINotImplementedError

            raise AINotImplementedError(
                f"Model '{model}' has no embed()", code="AI_EMBED_UNSUPPORTED"
            )
        self.embed_calls += 1
        return [_sha_vector(text) for text in texts]


def embed_gateway() -> AIGateway:
    """Return a gateway serving the fake embedding provider."""
    return AIGateway(adapters={"fake": EmbedAdapter()})


def patch_knowledge_gateway(monkeypatch: Any, gateway: AIGateway) -> None:
    """Route knowledge embedding through a deterministic fake gateway."""
    import app.modules.knowledge.embeddings as embeddings

    monkeypatch.setattr(embeddings, "build_gateway", lambda: gateway)


def configure_fake_embedding(monkeypatch: Any) -> AIGateway:
    """Point settings at the fake embedding model AND route the gateway.

    `EmbeddingService` reads `ai_default_provider`/`ai_embed_model`/dims from
    settings and builds the gateway itself, so tests must override all three of
    provider, model and the module-level `build_gateway`.
    """
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "fake")
    monkeypatch.setenv("AI_EMBED_MODEL", "fake-embedding")
    monkeypatch.setenv("AI_EMBED_DIMENSIONS", "1536")
    from config.settings import get_settings

    get_settings.cache_clear()
    gateway = embed_gateway()
    patch_knowledge_gateway(monkeypatch, gateway)
    return gateway


def activate_source(
    client: TestClient,
    auth_header: Any,
    *,
    organization_id: int,
    source_id: int,
    sub: str = OWNER,
) -> dict[str, Any]:
    resp = client.post(
        f"/api/v1/organizations/{organization_id}/knowledge/sources/{source_id}/status",
        json={"action": "activate"},
        headers=auth_header(sub),
    )
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


__all__ = [
    "EmbedAdapter",
    "MANAGER",
    "OTHER",
    "OWNER",
    "VIEWER",
    "activate_source",
    "configure_fake_embedding",
    "create_source",
    "embed_gateway",
    "patch_knowledge_gateway",
    "provision_phase6",
    "seed_chunk",
    "seed_document",
    "seed_ready_document",
    "seed_source",
]
