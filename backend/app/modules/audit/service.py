"""Audit log service (D-AUTH). Every security-relevant action is recorded."""

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.identity import AuditLog


def record_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    organization_id: int | None = None,
    user_id: int | None = None,
    auth_subject: str | None = None,
    outcome: str = "success",
    request: Request | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an append-only audit event.

    Call this within a request that already holds a session; the enclosing
    transaction is committed here. `request` is used only for IP attribution.
    """
    ip_address = None
    if request is not None and request.client is not None:
        ip_address = request.client.host

    entry = AuditLog(
        organization_id=organization_id,
        user_id=user_id,
        actor_auth_subject=auth_subject,
        event_type=action,
        outcome=outcome,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        details=json.dumps(details, default=str) if details else None,
        created_at=datetime.now(UTC),
    )
    db.add(entry)
    db.commit()
    return entry
