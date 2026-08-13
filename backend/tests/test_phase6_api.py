"""Phase 6 API tests: sources, upload->ingest->retrieve, RBAC, tenant isolation.

Runs the real FastAPI app in eager-Celery mode so uploads run the full
parse->clean->chunk->embed->store pipeline inline (no broker) against the
in-memory DB with a deterministic fake embedding gateway. Locks the §17/§19
matrix: reads VIEWER+, mutations MANAGER+, cross-tenant 404 (never 403/409),
upload abuse (size/spoof/type/duplicate), embedding-model mismatch 409, and
retrieval provenance citations.
"""

from __future__ import annotations

import io
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from tests.phase6_helpers import (
    OTHER,
    OWNER,
    VIEWER,
    configure_fake_embedding,
    create_source,
    provision_phase6,
    seed_ready_document,
)


def _upload(
    client: TestClient,
    auth_header: Any,
    org_id: int,
    source_id: int,
    *,
    filename: str,
    data: bytes,
    sub: str = OWNER,
) -> Any:
    return client.post(
        f"/api/v1/organizations/{org_id}/knowledge/sources/{source_id}/documents/upload",
        files=[("files", (filename, io.BytesIO(data), "application/octet-stream"))],
        headers=auth_header(sub),
    )


def _retrieve_get(
    client: TestClient,
    auth_header: Any,
    org_id: int,
    query: str,
    *,
    sub: str = VIEWER,
    k: int = 5,
) -> Any:
    return client.get(
        f"/api/v1/organizations/{org_id}/knowledge/retrieve",
        params={"query": query, "k": k},
        headers=auth_header(sub),
    )


def _seed_upload_flow(
    client: TestClient,
    auth_header: Any,
    db: Session,
    monkeypatch: Any,
) -> dict[str, Any]:
    """Org + ACTIVE source + a READY ingested doc via the real eager pipeline."""
    env = provision_phase6(client, auth_header, db)
    configure_fake_embedding(monkeypatch)
    org_id = env["org"]["id"]
    source = create_source(client, auth_header, organization_id=org_id)
    activate = client.post(
        f"/api/v1/organizations/{org_id}/knowledge/sources/{source['id']}/status",
        json={"action": "activate"},
        headers=auth_header(OWNER),
    )
    assert activate.status_code == 200, activate.text
    return {**env, "org_id": org_id, "source": source}


# --- source lifecycle --------------------------------------------------------
def test_source_lifecycle(client, auth_header, db, monkeypatch) -> None:
    env = provision_phase6(client, auth_header, db)
    org_id = env["org"]["id"]
    created = create_source(client, auth_header, organization_id=org_id)
    assert created["status"] == "DRAFT"

    url = f"/api/v1/organizations/{org_id}/knowledge/sources/{created['id']}/status"
    transitions = (
        ("activate", "ACTIVE"),
        ("disable", "DISABLED"),
        ("activate", "ACTIVE"),
        ("archive", "ARCHIVED"),
    )
    for action, expected in transitions:
        resp = client.post(url, json={"action": action}, headers=auth_header(OWNER))
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == expected

    # ARCHIVED is terminal: no further transitions.
    resp = client.post(url, json={"action": "activate"}, headers=auth_header(OWNER))
    assert resp.status_code == 409
    assert resp.json()["code"] == "ILLEGAL_TRANSITION"


def test_upload_source_requires_url(client, auth_header, db, monkeypatch) -> None:
    env = provision_phase6(client, auth_header, db)
    resp = client.post(
        f"/api/v1/organizations/{env['org']['id']}/knowledge/sources",
        json={"source_type": "WEBSITE", "name": "No url"},
        headers=auth_header(OWNER),
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "ERR_SOURCE_INVALID"


# --- upload -> ingest -> retrieve (full pipeline) ----------------------------
def test_upload_ingest_retrieve_flow(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]

    resp = _upload(
        client, auth_header, org_id, source_id,
        filename="pricing.txt", data=b"Starter plan costs $29/mo. Growth costs $49/mo.",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["accepted"] == 1 and len(body["document_ids"]) == 1

    doc_id = body["document_ids"][0]
    # The eager worker finished PENDING -> PROCESSING -> READY synchronously.
    doc = db.get(KnowledgeDocument, doc_id)
    assert doc is not None
    assert doc.ingestion_status == "READY"
    assert doc.version == 1
    assert doc.embed_model == "fake-embedding"
    assert doc.embed_dimensions == 1536
    assert doc.content_hash is not None
    chunk = (
        db.query(KnowledgeChunk)
        .filter(KnowledgeChunk.document_id == doc_id, KnowledgeChunk.status == "ACTIVE")
        .one()
    )
    assert chunk.position == 1

    retrieved = _retrieve_get(client, auth_header, org_id, "pricing")
    assert retrieved.status_code == 200, retrieved.text
    results = retrieved.json()["results"]
    assert len(results) >= 1
    citation = results[0]["citation"]
    assert citation["document_id"] == doc_id
    assert citation["source_id"] == source_id
    assert citation["score"] >= 0.0


def test_upload_same_content_is_duplicate_rejection(
    client, auth_header, db, monkeypatch
) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    data = b"same bytes every time for dedup"
    first = _upload(client, auth_header, org_id, source_id, filename="dup.txt", data=data)
    assert first.status_code == 200 and first.json()["accepted"] == 1
    second = _upload(client, auth_header, org_id, source_id, filename="dup.txt", data=data)
    assert second.status_code == 200
    body = second.json()
    assert body["accepted"] == 0
    codes = {r["code"] for r in body["rejected"]}
    assert "ERR_UPLOAD_DUPLICATE" in codes


def test_upload_replaces_changed_content_same_name(
    client, auth_header, db, monkeypatch
) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    first = _upload(
        client, auth_header, org_id, source_id, filename="v.txt", data=b"version one content"
    )
    assert first.status_code == 200 and first.json()["accepted"] == 1
    doc_id = first.json()["document_ids"][0]

    second = _upload(
        client, auth_header, org_id, source_id, filename="v.txt", data=b"version two content"
    )
    assert second.status_code == 200 and second.json()["accepted"] == 1
    assert second.json()["document_ids"][0] == doc_id

    doc = db.get(KnowledgeDocument, doc_id)
    assert doc is not None
    assert doc.version == 2
    assert doc.ingestion_status == "READY"


# --- upload abuse ------------------------------------------------------------
def test_upload_oversize_rejected(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    resp = _upload(
        client, auth_header, env["org_id"], env["source"]["id"],
        filename="big.txt", data=b"x" * (20 * 1024 * 1024 + 1),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == 0
    codes = {r["code"] for r in body["rejected"]}
    assert "ERR_UPLOAD_SIZE" in codes


def test_upload_spoof_extension_rejected(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    # A .pdf whose magic bytes are HTML is a spoof (SEC-04/§9) — rejected.
    resp = _upload(
        client, auth_header, env["org_id"], env["source"]["id"],
        filename="fake.pdf", data=b"<!DOCTYPE html><html>not a real pdf</html>",
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == 0
    codes = {r["code"] for r in body["rejected"]}
    assert "ERR_UPLOAD_SPOOF" in codes


def test_upload_forbidden_extension_rejected(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    resp = _upload(
        client, auth_header, env["org_id"], env["source"]["id"],
        filename="evil.exe", data=b"MZ....",
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == 0
    assert any(r["code"] == "ERR_UPLOAD_TYPE" for r in body["rejected"])


def test_upload_sniff_wins_over_extension(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    # A .txt whose magic is HTML is treated as HTML (sniffed, never lost).
    resp = _upload(
        client, auth_header, env["org_id"], env["source"]["id"],
        filename="page.txt", data=b"<!DOCTYPE html><html><body>hello</body></html>",
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["accepted"] == 1
    doc_id = resp.json()["document_ids"][0]
    doc = db.get(KnowledgeDocument, doc_id)
    assert doc is not None
    assert doc.document_type == "HTML"


def test_upload_to_archived_source_rejected(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    client.post(
        f"/api/v1/organizations/{org_id}/knowledge/sources/{source_id}/status",
        json={"action": "archive"}, headers=auth_header(OWNER),
    )
    resp = _upload(client, auth_header, org_id, source_id, filename="later.txt", data=b"nope")
    assert resp.status_code == 400
    assert resp.json()["code"] == "ERR_UPLOAD_SOURCE_STATE"


# --- retrieval semantics -----------------------------------------------------
def test_embedding_model_mismatch_is_409(client, auth_header, db, monkeypatch) -> None:
    env = provision_phase6(client, auth_header, db)
    configure_fake_embedding(monkeypatch)
    org_id = env["org"]["id"]
    source = create_source(client, auth_header, organization_id=org_id)
    seed_ready_document(
        db,
        organization_id=org_id,
        source_id=source["id"],
        title="other-model.txt",
        text="chunk embedded under a different model",
        embed_model="text-embedding-3-small",
        embed_dimensions=1536,
    )
    resp = _retrieve_get(client, auth_header, org_id, "anything")
    assert resp.status_code == 409
    assert resp.json()["code"] == "ERR_EMBEDDING_MODEL_MISMATCH"


def test_retrieve_cross_tenant_isolation(client, auth_header, db, monkeypatch) -> None:
    env = provision_phase6(client, auth_header, db)
    configure_fake_embedding(monkeypatch)
    org_id, other_id = env["org"]["id"], env["other_org"]["id"]
    source = create_source(client, auth_header, organization_id=org_id)
    client.post(
        f"/api/v1/organizations/{org_id}/knowledge/sources/{source['id']}/status",
        json={"action": "activate"}, headers=auth_header(OWNER),
    )
    other_source = client.post(
        f"/api/v1/organizations/{other_id}/knowledge/sources",
        json={"source_type": "UPLOAD", "name": "Other source"},
        headers=auth_header(OTHER),
    )
    assert other_source.status_code == 201, other_source.text
    seed_ready_document(
        db, organization_id=org_id, source_id=source["id"],
        title="secret.txt", text="MAHA confidential internal strategic documents",
    )
    seed_ready_document(
        db, organization_id=other_id, source_id=other_source.json()["id"],
        title="public.txt", text="publicly listed pricing is $10 per month",
    )

    resp = _retrieve_get(client, auth_header, org_id, "internal strategic plans")
    assert resp.status_code == 200, resp.text
    result = resp.json()["results"]
    assert all(r["citation"]["document_title"].startswith("secret") for r in result)

    # The other tenant's member cannot see the first tenant's chunks either.
    other_resp = _retrieve_get(
        client, auth_header, other_id, "internal strategic plans", sub=OTHER
    )
    assert other_resp.status_code == 200, other_resp.text
    assert all(
        r["citation"]["document_title"].startswith("public")
        for r in other_resp.json()["results"]
    )


# --- RBAC --------------------------------------------------------------------
def test_mutations_require_manager(client, auth_header, db, monkeypatch) -> None:
    env = provision_phase6(client, auth_header, db)
    org_id = env["org"]["id"]
    # Read is OK for a VIEWER.
    assert client.get(
        f"/api/v1/organizations/{org_id}/knowledge/sources",
        headers=auth_header(VIEWER),
    ).status_code == 200

    for method, url in (
        ("post", f"/organizations/{org_id}/knowledge/sources"),
        ("patch", f"/organizations/{org_id}/knowledge/sources/1"),
        ("post", f"/organizations/{org_id}/knowledge/sources/1/status"),
        ("post", f"/organizations/{org_id}/knowledge/sources/1/crawl"),
        ("post", f"/organizations/{org_id}/knowledge/sources/1/documents/upload"),
        ("post", f"/organizations/{org_id}/knowledge/documents/1/reindex"),
        ("delete", f"/organizations/{org_id}/knowledge/documents/1"),
    ):
        kwargs = {"headers": auth_header(VIEWER)}
        if method == "post":
            kwargs["json"] = {}
        resp = client.request(method, f"/api/v1{url}", **kwargs)
        assert resp.status_code == 403, (method, url, resp.text)


def test_cross_tenant_value_is_404(client, auth_header, db, monkeypatch) -> None:
    env = provision_phase6(client, auth_header, db)
    configure_fake_embedding(monkeypatch)
    org_id = env["org"]["id"]
    source = create_source(client, auth_header, organization_id=org_id)
    seed_ready_document(db, organization_id=org_id, source_id=source["id"])
    env["org"]["id"]  # noqa: B018 - org known
    other_id = env["other_org"]["id"]

    # Over hits against the foreign org must 404 (never 403/409).
    assert client.get(
        f"/api/v1/organizations/{other_id}/knowledge/sources/{source['id']}",
        headers=auth_header(OWNER),
    ).status_code == 404
    assert client.post(
        f"/api/v1/organizations/{other_id}/knowledge/sources",
        json={"source_type": "UPLOAD", "name": "zzz"},
        headers=auth_header(OWNER),
    ).status_code == 404
    assert client.post(
        f"/api/v1/organizations/{other_id}/knowledge/sources/{source['id']}/status",
        json={"action": "activate"},
        headers=auth_header(OWNER),
    ).status_code == 404


def test_delete_source_cascades_documents(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    resp = _upload(
        client, auth_header, org_id, source_id,
        filename="delete-me.txt", data=b"content to be removed",
    )
    doc_id = resp.json()["document_ids"][0]

    resp = client.delete(
        f"/api/v1/organizations/{org_id}/knowledge/sources/{source_id}",
        headers=auth_header(OWNER),
    )
    assert resp.status_code == 200, resp.text
    assert db.get(KnowledgeDocument, doc_id) is None
    chunks = db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc_id).count()
    assert chunks == 0


def test_delete_document_removes_chunks(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    resp = _upload(
        client, auth_header, org_id, source_id,
        filename="solo.txt", data=b"a single document to delete",
    )
    doc_id = resp.json()["document_ids"][0]

    resp = client.delete(
        f"/api/v1/organizations/{org_id}/knowledge/documents/{doc_id}",
        headers=auth_header(OWNER),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted"] == doc_id
    assert db.get(KnowledgeDocument, doc_id) is None
    assert db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc_id).count() == 0


def test_document_detail_returns_bounded_preview(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    long_text = ("A sentence with meaningful content. " * 400).encode()
    resp = _upload(
        client, auth_header, org_id, source_id,
        filename="long.txt", data=long_text,
    )
    doc_id = resp.json()["document_ids"][0]

    resp = client.get(
        f"/api/v1/organizations/{org_id}/knowledge/documents/{doc_id}",
        headers=auth_header(VIEWER),
    )
    assert resp.status_code == 200, resp.text
    detail = resp.json()
    assert detail["id"] == doc_id
    assert detail["ingestion_status"] == "READY"
    assert len(detail["content_preview"]) <= 6_000


def test_reindex_bumps_version(client, auth_header, db, monkeypatch) -> None:
    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    resp = _upload(
        client, auth_header, org_id, source_id,
        filename="reindex.txt", data=b"original indexes content",
    )
    doc_id = resp.json()["document_ids"][0]

    resp = client.post(
        f"/api/v1/organizations/{org_id}/knowledge/documents/{doc_id}/reindex",
        headers=auth_header(OWNER),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["ingestion_status"] == "READY"
    doc = db.get(KnowledgeDocument, doc_id)
    assert doc is not None and doc.version == 2

    # A re-upload after deletion of the row (cooperative) is a new id.
    resp = client.delete(
        f"/api/v1/organizations/{org_id}/knowledge/documents/{doc_id}",
        headers=auth_header(OWNER),
    )
    assert resp.status_code == 200
    db.expire_all()
    assert db.get(KnowledgeDocument, doc_id) is None


def test_audit_events_recorded_for_mutations(client, auth_header, db, monkeypatch) -> None:
    from app.models.identity import AuditLog

    env = _seed_upload_flow(client, auth_header, db, monkeypatch)
    org_id, source_id = env["org_id"], env["source"]["id"]
    resp = _upload(
        client, auth_header, org_id, source_id,
        filename="audited.txt", data=b"audited content",
    )
    assert resp.status_code == 200
    client.get(
        f"/api/v1/organizations/{org_id}/knowledge/retrieve",
        params={"query": "audited"},
        headers=auth_header(VIEWER),
    )

    rows = (
        db.query(AuditLog)
        .filter(AuditLog.organization_id == org_id)
        .order_by(AuditLog.id)
        .all()
    )
    event_types = {row.event_type for row in rows}
    assert "knowledge.source.created" in event_types
    assert "knowledge.source.status_changed" in event_types
    assert "knowledge.document.uploaded" in event_types
    assert "knowledge.document.status_changed" in event_types
    assert "knowledge.retrieve" in event_types


def test_crawl_endpoint_requires_website_source(client, auth_header, db, monkeypatch) -> None:
    env = provision_phase6(client, auth_header, db)
    org_id = env["org"]["id"]
    source = create_source(client, auth_header, organization_id=org_id)  # UPLOAD
    resp = client.post(
        f"/api/v1/organizations/{org_id}/knowledge/sources/{source['id']}/crawl",
        headers=auth_header(OWNER),
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "ERR_CRAWL_SOURCE"


def test_crawl_config_out_of_bounds_is_422(client, auth_header, db, monkeypatch) -> None:
    """Client-supplied crawl knobs are bounded (25 pages / depth 2 / rate >= 0);
    an out-of-range value fails validation — it cannot lift the hard caps."""
    env = provision_phase6(client, auth_header, db)
    org_id = env["org"]["id"]

    base = client.post(
        f"/api/v1/organizations/{org_id}/knowledge/sources",
        json={
            "source_type": "WEBSITE",
            "name": "Site",
            "url": "https://example.com/",
            "crawl_config": {"max_pages": 9999, "depth": 99, "rate_limit_seconds": 0},
        },
        headers=auth_header(OWNER),
    )
    assert base.status_code == 422

    ok = client.post(
        f"/api/v1/organizations/{org_id}/knowledge/sources",
        json={
            "source_type": "WEBSITE",
            "name": "Site",
            "url": "https://example.com/",
            "crawl_config": {"max_pages": 10, "depth": 1, "rate_limit_seconds": 1.0},
        },
        headers=auth_header(OWNER),
    )
    assert ok.status_code == 201, ok.text


def test_delete_document_removes_storage_object(
    client, auth_header, db, monkeypatch, tmp_path
) -> None:
    """Deleting a document must remove its raw storage object (deletion
    consistency) as well as the index rows."""
    monkeypatch.setenv("KNOWLEDGE_STORAGE_ROOT", str(tmp_path))
    from config.settings import get_settings

    get_settings.cache_clear()
    try:
        env = _seed_upload_flow(client, auth_header, db, monkeypatch)
        org_id, source_id = env["org_id"], env["source"]["id"]
        resp = _upload(
            client, auth_header, org_id, source_id,
            filename="gc.txt", data=b"raw bytes that must be garbage collected",
        )
        doc_id = resp.json()["document_ids"][0]

        from app.modules.knowledge.storage import get_storage_service

        storage = get_storage_service()
        doc = db.get(KnowledgeDocument, doc_id)
        assert doc is not None and doc.storage_slot is not None
        slot = doc.storage_slot
        assert storage.retrieve(slot) is not None

        client.delete(
            f"/api/v1/organizations/{org_id}/knowledge/documents/{doc_id}",
            headers=auth_header(OWNER),
        )
        db.expire_all()
        assert db.get(KnowledgeDocument, doc_id) is None
        assert storage.retrieve(slot) is None
    finally:
        get_settings.cache_clear()
