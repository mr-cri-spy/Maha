"""Tenant-scoped data-access layer.

Every tenant-owned query goes through `TenantRepository` (or the
`get_tenant_or_404` helper) so an organization filter is structurally applied
before any row can be returned (TR-01). `organization_id` is always injected
from the request context here — never taken from client input (D-AUTH).
"""

from __future__ import annotations

from typing import Generic, TypeVar

from fastapi import HTTPException, status
from sqlalchemy.orm import Query, Session

ModelT = TypeVar("ModelT")


class TenantRepository(Generic[ModelT]):
    """CRUD guards on a model, scoped to a single organization.

    The org filter is applied to every read/write path; callers can never
    reference a row of another organization without a database-level
    constraint being the last line of defense.
    """

    def __init__(self, db: Session, model: type[ModelT], organization_id: int) -> None:
        self._db = db
        self._model = model
        self._organization_id = organization_id

    @property
    def model(self) -> type[ModelT]:
        """The managed model class."""
        return self._model

    def _org_filter(self, query: Query) -> Query:
        """Apply the mandatory tenant filter when the model is org-owned."""
        if hasattr(self._model, "organization_id"):
            return query.filter(self._model.organization_id == self._organization_id)  # type: ignore[attr-defined]
        return query

    def scoped_query(self) -> Query:
        """The org-scoped base query for ad-hoc filtering on top."""
        return self._org_filter(self._db.query(self._model))

    def get(self, entity_id: int) -> ModelT | None:
        """Fetch by PK, but only within the tenant."""
        return self.scoped_query().filter(self._model.id == entity_id).one_or_none()  # type: ignore[attr-defined]

    def get_or_404(self, entity_id: int) -> ModelT:
        """Fetch scoped; 404 (never 403) so tenants cannot be enumerated."""
        entity = self.get(entity_id)
        if entity is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{self._model.__name__} not found",
            )
        return entity

    def list(self, *, limit: int = 100, offset: int = 0, order_by: str = "id") -> list[ModelT]:
        """List rows within the tenant with deterministic ordering."""
        column = getattr(self._model, order_by)
        return (
            self.scoped_query()
            .order_by(column)
            .offset(offset)
            .limit(limit)
            .all()
        )

    def create(self, **values: object) -> ModelT:
        """Insert a row, forcing the tenant id from context, never from input."""
        if hasattr(self._model, "organization_id"):
            values["organization_id"] = self._organization_id
        entity = self._model(**values)
        self._db.add(entity)
        self._db.commit()
        self._db.refresh(entity)
        return entity

    def update(self, entity_id: int, **values: object) -> ModelT:
        """Update a row after verifying it belongs to the tenant."""
        entity = self.get_or_404(entity_id)
        if "organization_id" in values:
            # Never let a caller move a row across tenants.
            values.pop("organization_id")
        for field, value in values.items():
            setattr(entity, field, value)
        self._db.commit()
        self._db.refresh(entity)
        return entity

    def delete(self, entity_id: int) -> None:
        """Delete a row after verifying it belongs to the tenant."""
        entity = self.get_or_404(entity_id)
        self._db.delete(entity)
        self._db.commit()


def get_tenant_or_404(
    db: Session, model: type[ModelT], entity_id: int, organization_id: int
) -> ModelT:
    """Fetch a tenant-owned row or raise 404 (integration point for routes)."""
    return TenantRepository(db, model, organization_id).get_or_404(entity_id)
