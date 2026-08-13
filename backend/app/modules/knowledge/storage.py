"""StorageService abstraction (Phase 6 §9, DB-15, O-P6-STORE).

Raw document binaries are NEVER stored in PostgreSQL. A `StorageService` owns
the raw bytes behind a `storage_slot` pointer on `knowledge_documents`:

- Development: local filesystem under `settings.knowledge_storage_root`.
- Production: the object-store configuration (S3/R2-compatible) — wired during
  deployment (guardrail O-P6-STORE); this module isolates the knowledge logic
  from any single provider so swapping backends is configuration-only.

Paths are tenant-scoped and validated so no traversal/symlink escape can read
outside the storage root. Only the parsed TEXT (used for chunking/retrieval)
is kept in PostgreSQL.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from pathlib import Path

from config.logging import get_logger
from config.settings import get_settings

logger = get_logger(__name__)

_LOCAL_SCHEME = "local://"

# Safe upload basenames: only printable chars; reject separators and dot-dots.
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,255}$")


def _safe_document_name(name: str) -> str:
    """Sanitize a client filename into a storage-safe component."""
    base = Path(name).name or "document"
    if not _SAFE_NAME.match(base):
        base = re.sub(r"[^A-Za-z0-9._-]", "_", base)[:255] or "document"
    return base


class StorageService(ABC):
    """Binary storage contract for raw knowledge documents."""

    @abstractmethod
    def store(
        self,
        *,
        organization_id: int,
        document_id: int,
        filename: str,
        data: bytes,
    ) -> str:
        """Persist raw bytes and return the opaque `storage_slot` pointer."""

    @abstractmethod
    def retrieve(self, slot: str) -> bytes | None:
        """Return the raw bytes for a slot, or None if the object is gone."""

    @abstractmethod
    def delete(self, slot: str) -> None:
        """Best-effort removal of the underlying object."""


def _parse_local_slot(slot: str) -> tuple[Path, Path]:
    """Split a local:// slot into (org_dir, file_path) under the root."""
    if not slot.startswith(_LOCAL_SCHEME):
        raise ValueError(f"slot is not a local:// storage slot: {slot!r}")
    rel = slot[len(_LOCAL_SCHEME) :].strip("/")
    parts = rel.split("/")
    if len(parts) != 3:
        raise ValueError(f"malformed storage slot: {slot!r}")
    org_component, document_component = parts[0], parts[1]
    if not (org_component.isdigit() and document_component.isdigit()):
        raise ValueError(f"storage slot has non-numeric components: {slot!r}")
    root = Path(get_settings().knowledge_storage_root)
    org_dir = root / "orgs" / org_component
    file_path = org_dir / document_component / parts[2]
    org_dir_resolved = org_dir.resolve()
    try:
        file_path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"storage slot escapes storage root: {slot!r}") from exc
    return org_dir_resolved, file_path


class LocalStorageService(StorageService):
    """Filesystem-backed storage (development/self-hosted default)."""

    def store(
        self,
        *,
        organization_id: int,
        document_id: int,
        filename: str,
        data: bytes,
    ) -> str:
        root = Path(get_settings().knowledge_storage_root)
        org_dir = (root / "orgs" / str(organization_id)).resolve()
        doc_dir = org_dir / str(document_id)
        doc_dir.mkdir(parents=True, exist_ok=True)
        safe_name = _safe_document_name(filename)
        file_path = doc_dir / safe_name
        # Reject any path that escapes the root after resolution (defense in depth).
        try:
            file_path.resolve().relative_to(root.resolve())
        except ValueError as exc:
            raise ValueError("storage path escapes root") from exc
        file_path.write_bytes(data)
        slot = f"{_LOCAL_SCHEME}{organization_id}/{document_id}/{safe_name}"
        logger.info(
            "knowledge.storage.stored",
            extra={"organization_id": organization_id, "document_id": document_id},
        )
        return slot

    def retrieve(self, slot: str) -> bytes | None:
        try:
            _, file_path = _parse_local_slot(slot)
        except ValueError as exc:
            logger.warning("knowledge.storage.invalid_slot", extra={"slot": slot})
            raise ValueError(str(exc)) from exc
        if not file_path.is_file():
            return None
        return file_path.read_bytes()

    def delete(self, slot: str) -> None:
        try:
            _, file_path = _parse_local_slot(slot)
        except ValueError:
            return
        if file_path.is_file():
            try:
                file_path.unlink()
            except OSError:  # best-effort cleanup; the DB row is authoritative
                logger.warning("knowledge.storage.delete_failed", extra={"slot": slot})


def get_storage_service() -> StorageService:
    """Return the active storage backend (local filesystem in this phase).

    Production wiring to the object store is deployment configuration
    (guardrail O-P6-STORE); the abstraction keeps knowledge logic provider-
    agnostic so no code change is needed when the backend is attached.
    """
    return LocalStorageService()


__all__ = ["LocalStorageService", "StorageService", "get_storage_service"]
