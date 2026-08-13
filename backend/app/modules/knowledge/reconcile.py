"""Reconciliation sweep for the knowledge engine (Phase 6 §16/§21).

A Celery-beat job, DB-truth, mirrors Phase 5's `tasks/reconcile.py`:

- A document stuck in PROCESSING with an expired lease
  (`claimed_at` older than `LEASE_STALE_SECONDS`) is a crashed worker:
  if any ACTIVE chunks already exist (partial write) it is marked FAILED
  (`RUN_STALE`) so the partial set is never surfaced as READY; otherwise it is
  returned to PENDING so a fresh worker can retry (single retry, §16/§20).
- A document stuck in REINDEXING is restored to READY (the old chunk set was
  retained by the transactional design — re-index failures never leave a doc
  half-replaced, §21).

Only lapsed leases are touched (conditional updates), so a live worker is never
felled. All reconciliations are audited.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.constants import LEASE_STALE_SECONDS
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.modules.audit import events
from app.modules.audit.service import record_audit
from config.logging import get_logger

logger = get_logger(__name__)


def _rowcount(result: Any) -> int:
    return getattr(result, "rowcount", 0) or 0


def _actor(details: dict[str, Any]) -> dict[str, Any]:
    details["actor"] = "reconcile"
    return details


def _has_active_chunks(db: Session, organization_id: int, document_id: int) -> bool:
    return (
        db.query(KnowledgeChunk.id)
        .filter(
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeChunk.document_id == document_id,
            KnowledgeChunk.status == "ACTIVE",
        )
        .first()
        is not None
    )


def reconcile_stale_documents(db: Session) -> int:
    """Fail or re-enqueue documents whose processing lease lapsed."""
    cutoff = datetime.now(UTC) - timedelta(seconds=LEASE_STALE_SECONDS)
    stale = (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.ingestion_status.in_(("PROCESSING", "REINDEXING")),
            KnowledgeDocument.claimed_at < cutoff,
        )
        .all()
    )
    reconciled = 0
    for document in stale:
        if document.ingestion_status == "REINDEXING":
            # Old chunk set retained until commit -> safe to restore READY.
            result = db.execute(
                update(KnowledgeDocument)
                .where(
                    KnowledgeDocument.id == document.id,
                    KnowledgeDocument.organization_id == document.organization_id,
                    KnowledgeDocument.ingestion_status == "REINDEXING",
                )
                .values(
                    ingestion_status="READY",
                    claimed_at=None,
                    claimed_by=None,
                )
            )
            if _rowcount(result) != 1:
                continue
            db.commit()
            record_audit(
                db,
                action=events.KNOWLEDGE_DOCUMENT_STATUS_CHANGED,
                resource_type="knowledge_document",
                resource_id=str(document.id),
                organization_id=document.organization_id,
                user_id=None,
                details=_actor(
                    {
                        "from": "REINDEXING",
                        "to": "READY",
                        "error_code": "RUN_STALE_RESTORED",
                    }
                ),
            )
            db.commit()
            reconciled += 1
            continue

        # PROCESSING: decide FAILED (partial chunks) vs PENDING (retry once).
        has_partial = _has_active_chunks(db, document.organization_id, document.id)
        if has_partial:
            result = db.execute(
                update(KnowledgeDocument)
                .where(
                    KnowledgeDocument.id == document.id,
                    KnowledgeDocument.organization_id == document.organization_id,
                    KnowledgeDocument.ingestion_status == "PROCESSING",
                )
                .values(
                    ingestion_status="FAILED",
                    ingestion_error={
                        "code": "RUN_STALE",
                        "message": "Worker lapsed its lease mid-ingestion",
                    },
                    claimed_at=None,
                    claimed_by=None,
                )
            )
        else:
            result = db.execute(
                update(KnowledgeDocument)
                .where(
                    KnowledgeDocument.id == document.id,
                    KnowledgeDocument.organization_id == document.organization_id,
                    KnowledgeDocument.ingestion_status == "PROCESSING",
                )
                .values(
                    ingestion_status="PENDING",
                    claimed_at=None,
                    claimed_by=None,
                )
            )
        if _rowcount(result) != 1:
            continue
        db.commit()
        record_audit(
            db,
            action=events.KNOWLEDGE_DOCUMENT_STATUS_CHANGED,
            resource_type="knowledge_document",
            resource_id=str(document.id),
            organization_id=document.organization_id,
            user_id=None,
            details=_actor(
                {
                    "from": "PROCESSING",
                    "to": "FAILED" if has_partial else "PENDING",
                    "error_code": "RUN_STALE",
                    "partial_chunks": has_partial,
                }
            ),
        )
        db.commit()
        reconciled += 1
        logger.warning(
            "knowledge.reconcile.stale_document",
            extra={
                "organization_id": document.organization_id,
                "document_id": document.id,
                "partial_chunks": has_partial,
            },
        )
    return reconciled


def reconcile_knowledge(db: Session) -> dict[str, int]:
    """Run the knowledge reconciliation sweep; returns counts."""
    return {"stale_documents": reconcile_stale_documents(db)}


__all__ = ["reconcile_knowledge", "reconcile_stale_documents"]
