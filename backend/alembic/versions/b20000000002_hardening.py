"""Phase 2 database hardening (Phase 3 database foundation)

Revision ID: b20000000002
Revises: b20000000001
Create Date: 2026-08-13

Adds DB-level enforcement that Phase 2 only validated in the service layer:
a CHECK constraint on organization_members.role, plus an org-scoped audit
browse index. Additive and backward compatible.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "b20000000002"
down_revision: Union[str, Sequence[str], None] = "b20000000001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the role CHECK and the audit browse index."""
    op.create_check_constraint(
        "chk_org_members_role",
        "organization_members",
        "role IN ('OWNER', 'ADMIN', 'MANAGER', 'MEMBER', 'VIEWER')",
    )
    op.create_index(
        "ix_audit_org_created_at", "audit_logs", ["organization_id", "created_at"]
    )


def downgrade() -> None:
    """Drop the audit browse index and the role CHECK."""
    op.drop_index("ix_audit_org_created_at", table_name="audit_logs")
    op.drop_constraint("chk_org_members_role", "organization_members", type_="check")
