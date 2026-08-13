"""Canonical audit event vocabulary for Phase 3 business data (DB-14).

Centralized event names keep the audit trail consistent and greppable. Every
event is written through `app.modules.audit.service.record_audit` (append-only,
never updated/deleted).
"""

# Business profile
BUSINESS_PROFILE_CREATED = "business_profile.created"
BUSINESS_PROFILE_UPDATED = "business_profile.updated"

# AI employees
AI_EMPLOYEE_CREATED = "ai_employee.created"
AI_EMPLOYEE_UPDATED = "ai_employee.updated"
AI_EMPLOYEE_STATUS_CHANGED = "ai_employee.status_changed"
AI_EMPLOYEE_PRIMARY_CHANGED = "ai_employee.primary_changed"
AI_EMPLOYEE_DELETED = "ai_employee.deleted"

# Employee policy registries
EMPLOYEE_SKILL_CREATED = "employee_skill.created"
EMPLOYEE_SKILL_UPDATED = "employee_skill.updated"
EMPLOYEE_SKILL_DELETED = "employee_skill.deleted"
EMPLOYEE_TOOL_CREATED = "employee_tool.created"
EMPLOYEE_TOOL_UPDATED = "employee_tool.updated"
EMPLOYEE_TOOL_DELETED = "employee_tool.deleted"
EMPLOYEE_PERMISSION_CREATED = "employee_permission.created"
EMPLOYEE_PERMISSION_UPDATED = "employee_permission.updated"
EMPLOYEE_PERMISSION_DELETED = "employee_permission.deleted"

# Goals
GOAL_CREATED = "goal.created"
GOAL_UPDATED = "goal.updated"
GOAL_STATUS_CHANGED = "goal.status_changed"
GOAL_DELETED = "goal.deleted"

# AI operations (Phase 4)
AI_GENERATE = "ai.generate"
AI_ECHO = "ai.echo"
AI_POLICY_DENIED = "ai.policy_denied"
AI_BUDGET_STOPPED = "ai.budget_stopped"
AI_STATUS_BLOCKED = "ai.status_blocked"
AI_CONFIG_UPDATED = "ai.config.updated"
AI_USAGE_RECORDED = "ai.usage.recorded"
