"""MAHA Phase 6 Celery jobs (knowledge.ingest, knowledge.crawl).

EXECUTOR, never the decision-maker (§16): each job carries IDENTIFIERS only
(organization_id + document/source id + requester) and re-validates tenant +
current ingestion state in-DB (the CAS claim is the idempotency anchor §20).
The document/source row is created BEFORE its job is enqueued, so duplicate
delivery re-attaches to the SAME row — never a duplicate ingestion.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from celery import Celery, shared_task
from sqlalchemy.orm import Session

from app.modules.knowledge.crawl import CrawlService
from app.modules.knowledge.ingestion import IngestionService
from app.modules.knowledge.reconcile import reconcile_knowledge
from config.database import get_session_factory
from config.logging import get_logger

logger = get_logger(__name__)


def _session() -> Session:
    return get_session_factory()()  # type: ignore[no-any-return]


@shared_task(name="knowledge.ingest", bind=True, max_retries=2, default_retry_delay=30)
def ingest_document(
    self: Celery,
    organization_id: int,
    document_id: int,
    requested_by_user_id: int | None = None,
    reindex: bool = False,
) -> None:
    """Parse -> clean -> chunk -> embed -> store for one document row."""
    db = _session()
    try:
        IngestionService(db, organization_id).ingest_document(
            document_id=document_id,
            user_id=requested_by_user_id,
            reindex=reindex,
        )
    except Exception as exc:
        logger.exception(
            "tasks.job.knowledge_ingest_crashed",
            extra={"organization_id": organization_id, "document_id": document_id},
        )
        raise self.retry(exc=exc) from exc
    finally:
        db.close()


@shared_task(name="knowledge.crawl", bind=True, max_retries=1, default_retry_delay=30)
def crawl_source(
    self: Celery,
    organization_id: int,
    source_id: int,
    requested_by_user_id: int | None = None,
) -> None:
    """Bounded crawl (robots + rate-limit) of a WEBSITE source."""
    db = _session()
    try:
        CrawlService(db, organization_id).crawl(
            source_id=source_id,
            user_id=requested_by_user_id,
        )
    except Exception as exc:
        logger.exception(
            "tasks.job.knowledge_crawl_crashed",
            extra={"organization_id": organization_id, "source_id": source_id},
        )
        raise self.retry(exc=exc) from exc
    finally:
        db.close()


@shared_task(name="knowledge.reconcile", ignore_result=True)
def reconcile() -> None:
    """Beat sweep: stale PROCESSING/REINDEXING documents -> FAILED/READY."""
    db = _session()
    try:
        counts = reconcile_knowledge(db)
        logger.info("tasks.job.knowledge_reconcile_done", extra=counts)
    finally:
        db.close()


__all__ = ["crawl_source", "ingest_document", "reconcile"]
