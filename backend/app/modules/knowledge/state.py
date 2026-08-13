"""Authoritative knowledge lifecycle rules (Phase 6 §6).

The ONLY place allowed to decide whether a status transition is legal for
sources and documents. HTTP routes and workers never set `status` directly;
they compute the transition here (mirroring Phase 5's `StateMachine`). Rules
match the plan §6 and the DB CHECK constraints in `app/models/knowledge.py`.

- Sources:   DRAFT -> ACTIVE; ACTIVE <-> DISABLED; ACTIVE|DISABLED -> ARCHIVED.
- Documents: ingestion JOB progress — PENDING -> PROCESSING -> READY | FAILED;
             READY -> REINDEXING -> READY | FAILED; READY|FAILED|PENDING -> DELETING.
             Workers drive CLAIM/FAIL/READY/REINDEX_CLAIM/START_DELETE.
"""

from __future__ import annotations

from app.modules.knowledge.errors import IngestStateError, SourceStateError

# --- source transitions: (from, action) -> to -------------------------------
SOURCE_TRANSITIONS: dict[tuple[str, str], str] = {
    ("DRAFT", "activate"): "ACTIVE",
    ("DRAFT", "archive"): "ARCHIVED",
    ("ACTIVE", "disable"): "DISABLED",
    ("ACTIVE", "archive"): "ARCHIVED",
    ("DISABLED", "activate"): "ACTIVE",
    ("DISABLED", "archive"): "ARCHIVED",
}

# --- document ingestion transitions: (from, action) -> to -------------------
DOCUMENT_TRANSITIONS: dict[tuple[str, str], str] = {
    ("PENDING", "claim"): "PROCESSING",
    ("PENDING", "fail"): "FAILED",
    ("PROCESSING", "ready"): "READY",
    ("PROCESSING", "fail"): "FAILED",
    ("READY", "reindex_claim"): "REINDEXING",
    ("REINDEXING", "ready"): "READY",
    ("REINDEXING", "resume_ready"): "READY",
    ("REINDEXING", "fail"): "FAILED",
    # Cooperative deletes: any non-terminal state may be marked DELETING by a
    # human; the DELETE job removes chunks + row transactionally.
    ("PENDING", "start_delete"): "DELETING",
    ("PROCESSING", "start_delete"): "DELETING",
    ("READY", "start_delete"): "DELETING",
    ("REINDEXING", "start_delete"): "DELETING",
    # Stale-lease recovery (reconciliation sweep): back to a safe restartable
    # state, or FAILED when a crash happened mid-write (RUN_STALE).
    ("PROCESSING", "reset"): "PENDING",
    ("REINDEXING", "reset"): "READY",
    ("PROCESSING", "fail_stale"): "FAILED",
    ("REINDEXING", "fail_stale"): "READY",
}


def _apply(table: dict[tuple[str, str], str], entity: str, current: str, action: str) -> str:
    target = table.get((current, action))
    if target is None:
        raise IngestStateError(
            f"Illegal {entity} transition: {current} --{action}--> ?",
            code="ILLEGAL_TRANSITION",
        )
    return target


def transition_source(current: str, action: str) -> str:
    try:
        return _apply(SOURCE_TRANSITIONS, "source", current, action)
    except IngestStateError as exc:
        raise SourceStateError(exc.message, code=exc.code) from exc


def transition_document(current: str, action: str) -> str:
    return _apply(DOCUMENT_TRANSITIONS, "document", current, action)


__all__ = [
    "DOCUMENT_TRANSITIONS",
    "SOURCE_TRANSITIONS",
    "transition_document",
    "transition_source",
]
