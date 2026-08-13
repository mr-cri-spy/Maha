"""Phase 4 usage_records schema introspection tests.

Verifies the DB-level guarantees of the new metering table (BIGINT PK,
org FK, composite employee FK, CHECK constraints, tenant indexes) via
`Base.metadata`, independent of the ORM.
"""


from app.models.base import Base


def _table(name: str):
    return Base.metadata.tables[name]


def test_usage_records_registered() -> None:
    assert "usage_records" in Base.metadata.tables


def test_usage_records_bigint_pk() -> None:
    table = _table("usage_records")
    id_col = table.c.id
    assert id_col.primary_key
    assert id_col.type.python_type is int
    # The column uses a BigInteger type (with an Integer variant for SQLite).
    names = {t.__class__.__name__ for t in id_col.type._variant_mapping.values()}
    names.add(id_col.type.__class__.__name__)
    assert "BigInteger" in names or "INT" in str(id_col.type)


def test_usage_records_tenant_introspection() -> None:
    table = _table("usage_records")
    assert "organization_id" in table.c
    assert table.c.organization_id.nullable is False
    assert "ai_employee_id" in table.c
    assert "user_id" in table.c


def test_usage_records_composite_employee_fk_present() -> None:
    table = _table("usage_records")
    tuple_fks = {
        tuple(col.name for col in c.columns)
        for c in table.constraints
        if c.__class__.__name__ == "ForeignKeyConstraint"
    }
    assert ("organization_id", "ai_employee_id") in tuple_fks


def test_usage_records_status_check() -> None:
    table = _table("usage_records")
    checks = [c for c in table.constraints if c.__class__.__name__ == "CheckConstraint"]
    predicates = {c.sqltext.text for c in checks}
    combined = " ".join(predicates)
    assert "status IN" in combined
    for token in ("ok", "failed", "blocked", "denied", "budget"):
        assert token in combined


def test_usage_records_token_checks() -> None:
    table = _table("usage_records")
    checks = [c for c in table.constraints if c.__class__.__name__ == "CheckConstraint"]
    predicates = " ".join(c.sqltext.text for c in checks)
    assert "input_tokens >= 0" in predicates
    assert "output_tokens >= 0" in predicates
    assert "total_tokens >= 0" in predicates
    assert "latency_ms >= 0" in predicates
    assert "estimated_cost_usd >= 0" in predicates


def test_usage_records_indexes() -> None:
    table = _table("usage_records")
    index_cols = {tuple(idx.columns.keys()) for idx in table.indexes}
    assert ("organization_id", "created_at") in index_cols
    assert ("organization_id", "ai_employee_id", "created_at") in index_cols
    assert ("request_id",) in index_cols


def test_usage_records_model_directive() -> None:
    """The model class itself is importable and wired (module-level check)."""
    from app.models.usage import UsageRecord as UR

    assert UR.__tablename__ == "usage_records"


def test_organization_budget_columns_and_checks() -> None:
    """Review decision 1: the org-wide AI budget ceiling and enforcement ledger
    exist on `organizations` with DB CHECKs mirroring b40000000002.
    """
    from app.models.constants import DEFAULT_ORG_DAILY_AI_BUDGET

    table = _table("organizations")
    assert "ai_daily_budget_usd" in table.c
    assert "ai_daily_spent_usd" in table.c
    assert "ai_daily_spent_date" in table.c
    assert DEFAULT_ORG_DAILY_AI_BUDGET == 25.0
    checks = [c for c in table.constraints if c.__class__.__name__ == "CheckConstraint"]
    predicates = {c.sqltext.text for c in checks}
    combined = " ".join(predicates)
    assert "ai_daily_budget_usd >= 0" in combined
    assert "ai_daily_spent_usd >= 0" in combined


def test_ai_employee_budget_ledger_columns_and_checks() -> None:
    """Review decision 1: the employee-level ledger parity + non-negative CHECK."""
    table = _table("ai_employees")
    assert "ai_daily_spent_usd" in table.c
    assert "ai_daily_spent_date" in table.c
    checks = [c for c in table.constraints if c.__class__.__name__ == "CheckConstraint"]
    predicates = " ".join(c.sqltext.text for c in checks)
    assert "ai_daily_spent_usd >= 0" in predicates
