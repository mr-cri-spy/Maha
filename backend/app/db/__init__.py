"""Data-access package: tenant-scoped repository layer."""

from app.db.base_repository import TenantRepository, get_tenant_or_404

__all__ = ["TenantRepository", "get_tenant_or_404"]
