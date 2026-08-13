"""Phase 3 DB-level tenant isolation + repository tests.

The composite (organization_id, employee_id) FKs must make a cross-tenant
attachment structurally impossible: attaching a policy row (or a goal) to an
employee of a DIFFERENT organization has to fail at the database layer, not
just in the application. Also covers the repository's mandatory org filter.
"""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base_repository import TenantRepository
from app.models.business import BusinessProfile
from app.models.employee import (
    AIEmployee,
    EmployeePermission,
    EmployeeSkill,
    EmployeeTool,
)
from app.models.goal import Goal
from app.models.identity import Organization, User


def _seed_two_orgs(db: Session) -> tuple[int, int]:
    org_a = Organization(name="Org A", slug="org-a")
    org_b = Organization(name="Org B", slug="org-b")
    db.add_all([org_a, org_b])
    db.flush()
    user = User(auth_subject="seed-user", email="seed@example.com", full_name="Seed")
    db.add(user)
    db.flush()

    maya_a = AIEmployee(
        organization_id=org_a.id,
        created_by_user_id=user.id,
        name="Maya A",
        employee_type="MARKETING",
        status="ACTIVE",
        autonomy_level=2,
        is_primary=True,
    )
    maya_b = AIEmployee(
        organization_id=org_b.id,
        created_by_user_id=user.id,
        name="Maya B",
        employee_type="MARKETING",
        status="ACTIVE",
        autonomy_level=2,
        is_primary=True,
    )
    db.add_all([maya_a, maya_b])
    db.flush()
    db.commit()
    return org_a.id, org_b.id


def test_cross_tenant_skill_fk_violation(db: Session) -> None:
    """Skill on Org A's employee can't be attached under Org B."""
    org_a, org_b = _seed_two_orgs(db)
    maya_a = db.query(AIEmployee).filter(
        AIEmployee.organization_id == org_a, AIEmployee.name == "Maya A"
    ).one()

    # Force the mismatch: org B context + employee A id.
    db.add(
        EmployeeSkill(
            organization_id=org_b,
            employee_id=maya_a.id,
            skill_key="seo",
            enabled=True,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_same_tenant_skill_ok(db: Session) -> None:
    """Same-tenant attachment passes the composite FK."""
    org_a, _ = _seed_two_orgs(db)
    maya_a = db.query(AIEmployee).filter(
        AIEmployee.organization_id == org_a, AIEmployee.name == "Maya A"
    ).one()
    db.add(
        EmployeeSkill(
            organization_id=org_a, employee_id=maya_a.id, skill_key="seo", enabled=True
        )
    )
    db.commit()


def test_cross_tenant_goal_employee_fk_violation(db: Session) -> None:
    """Goal under Org A can't reference Org B's employee (composite FK)."""
    org_a, org_b = _seed_two_orgs(db)
    maya_b = db.query(AIEmployee).filter(
        AIEmployee.organization_id == org_b, AIEmployee.name == "Maya B"
    ).one()

    db.add(
        Goal(
            organization_id=org_a,
            employee_id=maya_b.id,
            title="Cross tenant goal",
            objective_type="TRAFFIC",
            priority="HIGH",
            status="ACTIVE",
            source="MANUAL",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_duplicate_primary_employee_partial_unique(db: Session) -> None:
    """At most one primary employee per org (partial unique index)."""
    org_a, _ = _seed_two_orgs(db)
    db.add(
        AIEmployee(
            organization_id=org_a,
            name="Byte",
            employee_type="MARKETING",
            status="ACTIVE",
            autonomy_level=2,
            is_primary=True,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_duplicate_employee_name_per_org(db: Session) -> None:
    org_a, org_b = _seed_two_orgs(db)
    # Same name allowed in DIFFERENT orgs (unique is (org_id, name)).
    db.add(
        AIEmployee(
            organization_id=org_b,
            name="Maya A",
            employee_type="MARKETING",
            status="ACTIVE",
            autonomy_level=2,
            is_primary=False,
        )
    )
    db.commit()
    # Same name NOT allowed in the SAME org.
    db.add(
        AIEmployee(
            organization_id=org_a,
            name="Maya A",
            employee_type="MARKETING",
            status="ACTIVE",
            autonomy_level=2,
            is_primary=False,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_repository_scopes_all_reads(db: Session) -> None:
    """TenantRepository structurally filters every query by org."""
    org_a, org_b = _seed_two_orgs(db)
    maya_a = db.query(AIEmployee).filter(
        AIEmployee.organization_id == org_a, AIEmployee.name == "Maya A"
    ).one()

    repo = TenantRepository(db, AIEmployee, org_b)
    # Org B's repo must not see Org A's employee even with a direct id.
    assert repo.get(maya_a.id) is None

    # And creating always stamps the context org, never caller input.
    created = repo.create(
        name="From Repo",
        employee_type="MARKETING",
        status="ACTIVE",
        autonomy_level=2,
        is_primary=False,
        organization_id=org_a,  # caller tries to force another tenant
    )
    assert created.organization_id == org_b


def test_repository_get_or_404(db: Session) -> None:
    from fastapi import HTTPException

    org_a, _ = _seed_two_orgs(db)
    repo = TenantRepository(db, AIEmployee, org_a)
    with pytest.raises(HTTPException) as excinfo:
        repo.get_or_404(999999)
    assert excinfo.value.status_code == 404


def test_cascade_delete_employee_removes_skills(db: Session) -> None:
    org_a, _ = _seed_two_orgs(db)
    maya_a = db.query(AIEmployee).filter(
        AIEmployee.organization_id == org_a, AIEmployee.name == "Maya A"
    ).one()
    db.add(
        EmployeeSkill(
            organization_id=org_a, employee_id=maya_a.id, skill_key="seo", enabled=True
        )
    )
    db.add(
        EmployeeTool(
            organization_id=org_a,
            employee_id=maya_a.id,
            tool_key="hubspot",
            risk_level="HIGH",
            enabled=True,
        )
    )
    db.commit()

    db.delete(maya_a)
    db.commit()

    assert (
        db.query(EmployeeSkill).filter(EmployeeSkill.organization_id == org_a).count() == 0
    )
    assert (
        db.query(EmployeeTool).filter(EmployeeTool.organization_id == org_a).count() == 0
    )


def test_cascade_delete_organization_removes_all_phase3_data(db: Session) -> None:
    """Deleting the tenant wipes business_profiles/ai_employees and every child row."""
    org_a, org_b = _seed_two_orgs(db)
    maya_a = db.query(AIEmployee).filter(
        AIEmployee.organization_id == org_a, AIEmployee.name == "Maya A"
    ).one()
    db.add(BusinessProfile(organization_id=org_a, business_name="Acme", industry="Retail"))
    db.add(EmployeeSkill(organization_id=org_a, employee_id=maya_a.id, skill_key="seo"))
    db.add(
        EmployeeTool(
            organization_id=org_a, employee_id=maya_a.id, tool_key="hubspot", risk_level="HIGH"
        )
    )
    db.add(
        EmployeePermission(
            organization_id=org_a, employee_id=maya_a.id, permission_key="content.publish"
        )
    )
    db.add(
        Goal(
            organization_id=org_a,
            employee_id=maya_a.id,
            title="Grow",
            objective_type="TRAFFIC",
        )
    )
    db.commit()

    org = db.query(Organization).filter(Organization.id == org_a).one()
    db.delete(org)
    db.commit()

    assert db.query(BusinessProfile).filter(BusinessProfile.organization_id == org_a).count() == 0
    assert db.query(AIEmployee).filter(AIEmployee.organization_id == org_a).count() == 0
    assert db.query(EmployeeSkill).filter(EmployeeSkill.organization_id == org_a).count() == 0
    assert db.query(EmployeeTool).filter(EmployeeTool.organization_id == org_a).count() == 0
    assert (
        db.query(EmployeePermission).filter(EmployeePermission.organization_id == org_a).count()
        == 0
    )
    assert db.query(Goal).filter(Goal.organization_id == org_a).count() == 0
    # Org B is untouched by Org A's deletion.
    assert (
        db.query(AIEmployee).filter(AIEmployee.organization_id == org_b).count() == 1
    )
