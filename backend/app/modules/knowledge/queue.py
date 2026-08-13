"""Durable enqueue helper for Knowledge jobs (Phase 6 §16).

Mirrors Phase 5's `tasks/queue.py`: jobs are named tasks on the ONE root Celery
app and payloads carry IDENTIFIERS only (`organization_id` + the source/document
id + the requester). The worker re-validates membership + ingestion state in-DB
(executor, never decider). The DOCUMENT row is created BEFORE its job is
enqueued; duplicate delivery re-attaches to the SAME row via the CAS claim,
so no duplicate ingestion ever runs (§20).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from config.settings import get_settings

_JOB_INGEST = "knowledge.ingest"
_JOB_CRAWL = "knowledge.crawl"

_TASK_NAMES = (_JOB_INGEST, _JOB_CRAWL)


def _repo_root() -> Path:
    """Locate the repository root (contains `workers/`) by walking up."""
    path = Path(__file__).resolve()
    for parent in path.parents:
        if (parent / "workers").is_dir():
            return parent
    return path.parents[4]


def _ensure_workers_importable() -> None:
    root = str(_repo_root())
    if root not in sys.path:
        sys.path.insert(0, root)


def _celery_app() -> Any:
    try:
        from workers.celery_app import celery_app  # type: ignore[attr-defined]
    except ImportError:
        _ensure_workers_importable()
        from workers.celery_app import celery_app  # type: ignore[attr-defined]
    return celery_app


def _dispatch(name: str, payload: dict) -> None:
    assert name in _TASK_NAMES, f"Unknown Phase 6 job: {name}"
    settings = get_settings()
    if settings.celery_task_always_eager:
        # Inline execution without a broker (tests/dev where Celery is off).
        _ensure_workers_importable()
        from workers.knowledge_tasks import crawl_source, ingest_document

        if name == _JOB_INGEST:
            task_kwargs = dict(payload)
            task_kwargs.pop("reindex", None)
            ingest_document(reindex=bool(payload.get("reindex")), **task_kwargs)
        else:
            crawl_source(**payload)
        return
    _celery_app().send_task(name, kwargs=payload)


def enqueue_ingest(
    *,
    organization_id: int,
    document_id: int,
    requested_by_user_id: int | None,
    reindex: bool = False,
) -> None:
    """Enqueue the ingest job for an ALREADY-created PENDING document row.

    `reindex=True` marks an explicit re-index request (READY→REINDEXING on the
    worker); a plain ingest is never mistaken for one (§20).
    """
    _dispatch(
        _JOB_INGEST,
        {
            "organization_id": organization_id,
            "document_id": document_id,
            "requested_by_user_id": requested_by_user_id,
            "reindex": reindex,
        },
    )


def enqueue_crawl(
    *,
    organization_id: int,
    source_id: int,
    requested_by_user_id: int | None,
) -> None:
    """Enqueue the crawl job for a WEBSITE source."""
    _dispatch(
        _JOB_CRAWL,
        {
            "organization_id": organization_id,
            "source_id": source_id,
            "requested_by_user_id": requested_by_user_id,
        },
    )


__all__ = ["enqueue_crawl", "enqueue_ingest"]
