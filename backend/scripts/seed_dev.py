"""Development seed data (Phase 3) — idempotent, dev-only.

Creates a demo organization + owner user, the primary AI employee (Maya,
ACTIVE, autonomy L2), a default skill/tool/permission set, a business profile,
and a couple of sample goals. Safe to re-run: every entity is matched by a
natural key so no duplicates are created.

Run from `backend/`:
    python -m scripts.seed_dev
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.business import BusinessProfile
from app.models.employee import AIEmployee, EmployeePermission, EmployeeSkill, EmployeeTool
from app.models.goal import Goal
from app.models.identity import Organization, OrganizationMember, User
from config.database import get_session_factory
from config.logging import configure_logging, get_logger
from config.settings import get_settings

logger = get_logger(__name__)

DEMO_ORG_NAME = "Acme Marketing Co."
DEMO_USER_EMAIL = "demo@mashnu.ai"


def _get_or_create_user(db: Session, email: str) -> User:
    user = db.query(User).filter(User.email == email).one_or_none()
    if user is not None:
        return user
    user = User(auth_subject=f"seed-{email}", email=email, full_name="Demo Owner")
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _get_or_create_org(db: Session, owner: User) -> Organization:
    org = db.query(Organization).filter(Organization.name == DEMO_ORG_NAME).one_or_none()
    if org is not None:
        membership = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.organization_id == org.id,
                OrganizationMember.user_id == owner.id,
            )
            .one_or_none()
        )
        if membership is None:
            db.add(OrganizationMember(organization_id=org.id, user_id=owner.id, role="OWNER"))
            db.commit()
        return org
    org = Organization(name=DEMO_ORG_NAME, slug="acme-marketing-co")
    db.add(org)
    db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=owner.id, role="OWNER"))
    db.commit()
    db.refresh(org)
    logger.info("Created demo organization #%s", org.id)
    return org


def _get_or_create_employee(db: Session, org: Organization, owner: User) -> AIEmployee:
    employee = (
        db.query(AIEmployee)
        .filter(
            AIEmployee.organization_id == org.id,
            AIEmployee.name == "Maya",
        )
        .one_or_none()
    )
    if employee is not None:
        return employee
    employee = AIEmployee(
        organization_id=org.id,
        created_by_user_id=owner.id,
        name="Maya",
        employee_type="MARKETING",
        status="ACTIVE",
        autonomy_level=2,
        is_primary=True,
        system_instructions=(
            "You are Maya, the first Mashnu AI Employee. Plan and execute "
            "marketing work autonomously up to your autonomy level."
        ),
        personality={"tone": "professional", "communication_style": "concise"},
        working_hours={"timezone": "UTC", "available": "0-23"},
        configuration={"engine": "default", "approvals_required": True},
    )
    db.add(employee)
    db.commit()
    db.refresh(employee)
    logger.info("Created primary AI employee Maya (#%s)", employee.id)
    return employee


def _seed_employee_policy(
    db: Session, org: Organization, employee: AIEmployee, owner: User
) -> None:
    skills = [
        {"skill_key": "content-creation", "skill_name": "Content Creation"},
        {"skill_key": "seo", "skill_name": "SEO"},
        {"skill_key": "social-media", "skill_name": "Social Media Management"},
        {"skill_key": "email-marketing", "skill_name": "Email Marketing"},
        {"skill_key": "analytics", "skill_name": "Marketing Analytics"},
    ]
    for item in skills:
        existing_skill = (
            db.query(EmployeeSkill)
            .filter(
                EmployeeSkill.organization_id == org.id,
                EmployeeSkill.employee_id == employee.id,
                EmployeeSkill.skill_key == item["skill_key"],
            )
            .one_or_none()
        )
        if existing_skill is None:
            db.add(
                EmployeeSkill(
                    organization_id=org.id,
                    employee_id=employee.id,
                    created_by_user_id=owner.id,
                    skill_key=item["skill_key"],
                    skill_name=item["skill_name"],
                    enabled=True,
                )
            )
    tools = [
        {"tool_key": "hubspot", "tool_name": "HubSpot", "risk_level": "HIGH"},
        {
            "tool_key": "content-generator",
            "tool_name": "AI Content Generator",
            "risk_level": "LOW",
        },
        {
            "tool_key": "analytics-dashboards",
            "tool_name": "Analytics Dashboards",
            "risk_level": "LOW",
        },
    ]
    for item in tools:
        existing_tool = (
            db.query(EmployeeTool)
            .filter(
                EmployeeTool.organization_id == org.id,
                EmployeeTool.employee_id == employee.id,
                EmployeeTool.tool_key == item["tool_key"],
            )
            .one_or_none()
        )
        if existing_tool is None:
            db.add(
                EmployeeTool(
                    organization_id=org.id,
                    employee_id=employee.id,
                    created_by_user_id=owner.id,
                    tool_key=item["tool_key"],
                    tool_name=item["tool_name"],
                    enabled=True,
                    risk_level=item["risk_level"],
                )
            )

    permissions = [
        {"permission_key": "create-drafts", "permission_type": "AUTO"},
        {"permission_key": "publish-content", "permission_type": "APPROVAL"},
        {"permission_key": "send-email-campaigns", "permission_type": "APPROVAL"},
        {"permission_key": "access-payment-details", "permission_type": "DENIED"},
    ]
    for item in permissions:
        existing_permission = (
            db.query(EmployeePermission)
            .filter(
                EmployeePermission.organization_id == org.id,
                EmployeePermission.employee_id == employee.id,
                EmployeePermission.permission_key == item["permission_key"],
            )
            .one_or_none()
        )
        if existing_permission is None:
            db.add(
                EmployeePermission(
                    organization_id=org.id,
                    employee_id=employee.id,
                    created_by_user_id=owner.id,
                    permission_key=item["permission_key"],
                    permission_type=item["permission_type"],
                    enabled=True,
                )
            )

    db.commit()


def _get_or_create_business_profile(
    db: Session, org: Organization, owner: User
) -> BusinessProfile:
    profile = (
        db.query(BusinessProfile)
        .filter(BusinessProfile.organization_id == org.id)
        .one_or_none()
    )
    if profile is not None:
        return profile
    profile = BusinessProfile(
        organization_id=org.id,
        created_by_user_id=owner.id,
        business_name=DEMO_ORG_NAME,
        industry="Marketing Services",
        description="Full-service marketing for small business clients.",
        timezone="UTC",
        target_audience={"segments": ["SMB owners", "startup founders"]},
        products_services={"services": ["SEO", "Content", "Social", "Email"]},
        is_complete=True,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    logger.info("Created business profile #%s", profile.id)
    return profile


def _seed_goals(db: Session, org: Organization, employee: AIEmployee, owner: User) -> None:
    goals: list[dict] = [
        {
            "employee_id": employee.id,
            "title": "Grow organic website traffic",
            "objective_type": "TRAFFIC",
            "target_value": 100000,
            "unit": "sessions",
            "priority": "HIGH",
            "status": "ACTIVE",
            "deadline": datetime.now(UTC) + timedelta(days=90),
            "milestones": {"monthly": [25000, 50000, 75000, 100000]},
        },
        {
            "employee_id": None,
            "title": "Establish quarterly content calendar",
            "objective_type": "PROCESS",
            "priority": "MEDIUM",
            "status": "DRAFT",
            "milestones": {"asset_count": 48},
        },
    ]
    for item in goals:
        existing_goal = (
            db.query(Goal)
            .filter(
                Goal.organization_id == org.id,
                Goal.title == item["title"],
            )
            .one_or_none()
        )
        if existing_goal is None:
            db.add(
                Goal(
                    organization_id=org.id,
                    created_by_user_id=owner.id,
                    **item,
                )
            )
    db.commit()


def main() -> None:
    configure_logging(use_json=False)
    if get_settings().is_production:
        raise SystemExit("seed_dev is dev-only; refusing to run with ENVIRONMENT=production")
    db = get_session_factory()()
    try:
        owner = _get_or_create_user(db, DEMO_USER_EMAIL)
        org = _get_or_create_org(db, owner)
        employee = _get_or_create_employee(db, org, owner)
        _seed_employee_policy(db, org, employee, owner)
        _seed_goals(db, org, employee, owner)
        _get_or_create_business_profile(db, org, owner)
        db.commit()
        org_id = org.id
    finally:
        db.close()
    logger.info(
        "Seed complete. Demo org: %s (id=%s) | owner email: %s",
        DEMO_ORG_NAME,
        org_id,
        DEMO_USER_EMAIL,
    )


if __name__ == "__main__":
    main()
