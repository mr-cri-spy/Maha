"""Knowledge Engine module (Phase 6).

Exposes the org-scoped operations: sources, documents (ingestion), chunks, and
retrieval. Maintained invariants:

- Every entity is tenant-owned (`organization_id` NOT NULL) and reached only
  through an org-scoped repository (D-AUTH / TR-01).
- Lifecycle transitions route exclusively through `app.modules.knowledge.state`.
- AI embedding runs through the EXISTING gateway/metering stack — never a new
  provider architecture (plan §12, AI-01).
- Raw binaries live behind `StorageService` (a `storage_slot` pointer, never a
  PG blob, DB-15); only parsed text + vectors stay in PostgreSQL.
"""

from app.modules.knowledge.errors import KnowledgeError

__all__ = ["KnowledgeError"]
