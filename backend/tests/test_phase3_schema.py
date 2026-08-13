"""Phase 3 schema introspection tests (constraints, indexes, tenant FKs).

These tests verify the database-level guarantees independently of the ORM by
reading `Base.metadata` and, where possible, the live engine's DDL. They cover
the Phase 3 exit gate items: cross-tenant integrity via composite FKs, unique
keys, CHECK constraints, tenant indexes, and the primary-employee guarantee.
"""

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.models.base import Base
from app.models.business import BusinessProfile
from app.models.employee import (
    AIEmployee,
    EmployeePermission,
    EmployeeSkill,
    EmployeeTool,
)
from app.models.goal import Goal


def _table(name: str):
    return Base.metadata.tables[name]


def test_phase3_tables_registered() -> None:
    expected = {
        "business_profiles",
        "ai_employees",
        "employee_skills",
        "employee_tools",
        "employee_permissions",
        "goals",
    }
    assert expected <= set(Base.metadata.tables)


def test_tenant_column_on_all_phase3_tables() -> None:
    for name in (
        "business_profiles",
        "ai_employees",
        "employee_skills",
        "employee_tools",
        "employee_permissions",
        "goals",
    ):
        assert "organization_id" in _table(name).columns


def test_ai_employees_composite_org_unique() -> None:
    """(org, id) is unique → safe composite FK target for child policy rows."""
    table = _table("ai_employees")
    constraint = table.constraints.intersection(
        {c for c in table.constraints if getattr(c, "name", "") == "uq_ai_employees_org_id"}
    )
    assert len(constraint) == 1
    unique = constraint.pop()
    assert [c.name for c in unique.columns] == ["organization_id", "id"]


def test_employee_policy_composite_fk_references_org_employee() -> None:
    """Children can only reference an employee of the SAME organization."""
    for table_name, fk_name in (
        ("employee_skills", "fk_employee_skills_org_employee"),
        ("employee_tools", "fk_employee_tools_org_employee"),
        ("employee_permissions", "fk_employee_permissions_org_employee"),
        ("goals", "fk_goals_org_employee"),
    ):
        table = _table(table_name)
        fks = [
            c
            for c in table.foreign_key_constraints
            if getattr(c, "name", "") == fk_name
        ]
        assert len(fks) == 1, table_name
        fk = fks[0]
        assert [c.name for c in fk.columns] == ["organization_id", "employee_id"]
        targets = [element.target_fullname for element in fk.elements]
        assert targets == ["ai_employees.organization_id", "ai_employees.id"]


def test_primary_employee_partial_unique_index() -> None:
    """At most one primary (is_primary=true) employee per organization."""
    table = _table("ai_employees")
    index = table.indexes.intersection(
        {i for i in table.indexes if i.name == "uq_ai_employees_primary_org"}
    )
    assert len(index) == 1
    unique = index.pop()
    assert [c.name for c in unique.columns] == ["organization_id"]


def test_unique_names_and_keys() -> None:
    def _has(table_name: str, constraint_name: str) -> bool:
        table = _table(table_name)
        return any(
            getattr(c, "name", "") == constraint_name for c in table.constraints
        )

    assert _has("ai_employees", "uq_ai_employees_org_name")
    assert _has("business_profiles", "uq_business_profiles_org")
    assert _has("employee_skills", "uq_employee_skills_org_emp_key")
    assert _has("employee_tools", "uq_employee_tools_org_emp_key")
    assert _has("employee_permissions", "uq_employee_permissions_org_emp_key")


def test_check_constraints_present() -> None:
    table = _table("goals")
    names = {getattr(c, "name", "") for c in table.constraints}
    assert {"chk_goals_priority", "chk_goals_status", "chk_goals_source"} <= names

    tools = _table("employee_tools")
    tool_names = {getattr(c, "name", "") for c in tools.constraints}
    assert "chk_employee_tools_risk" in tool_names

    perms = _table("employee_permissions")
    perm_names = {getattr(c, "name", "") for c in perms.constraints}
    assert "chk_employee_permissions_type" in perm_names


def test_created_by_and_org_fk_behaviors() -> None:
    """created_by_user_id SET NULL; organization_id CASCADE."""
    table = _table("goals")
    created_fk = [
        c
        for c in table.foreign_key_constraints
        if any(e.target_fullname.startswith("users.") for e in c.elements)
    ][0]
    assert created_fk.ondelete == "SET NULL"

    org_fk = [
        c
        for c in table.foreign_key_constraints
        if any(e.target_fullname.startswith("organizations.") for e in c.elements)
    ][0]
    assert org_fk.ondelete == "CASCADE"


def test_goals_employee_id_nullable() -> None:
    """Org-level goals may omit employee_id."""
    assert _table("goals").columns["employee_id"].nullable


def test_engine_constraints_exist(db: Session) -> None:
    """Verify live DDL actually carries the composite FKs (dialect-agnostic)."""
    inspector = inspect(db.get_bind())
    for table_name in ("employee_skills", "employee_tools", "employee_permissions", "goals"):
        fk_info = inspector.get_foreign_keys(table_name)
        composite = [
            fk
            for fk in fk_info
            if {"organization_id", "employee_id"} <= set(fk["constrained_columns"])
        ]
        assert composite, f"missing composite FK on {table_name}"


def test_business_profile_models_importable() -> None:
    """The new models map 1:1 to their tables."""
    assert AIEmployee.__tablename__ == "ai_employees"
    assert EmployeeSkill.__tablename__ == "employee_skills"
    assert EmployeeTool.__tablename__ == "employee_tools"
    assert EmployeePermission.__tablename__ == "employee_permissions"
    assert Goal.__tablename__ == "goals"
    assert BusinessProfile.__tablename__ == "business_profiles"
