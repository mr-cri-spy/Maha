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

# Task engine (Phase 5) — every meaningful transition is auditable (§17).
PLAN_CREATED = "plan.created"
PLAN_UPDATED = "plan.updated"
PLAN_APPROVED = "plan.approved"
PLAN_REJECTED = "plan.rejected"
PLAN_SUPERSEDED = "plan.superseded"
PLAN_FAILED = "plan.failed"
TASK_CREATED = "task.created"
TASK_UPDATED = "task.updated"
TASK_STATUS_CHANGED = "task.status_changed"
TASK_QUEUED = "task.queued"
TASK_STARTED = "task.started"
TASK_COMPLETED = "task.completed"
TASK_FAILED = "task.failed"
TASK_CANCELLED = "task.cancelled"
TASK_RETRIED = "task.retried"
TASK_STEP_STARTED = "task_step.started"
TASK_STEP_COMPLETED = "task_step.completed"
TASK_STEP_FAILED = "task_step.failed"
TASK_STEP_SKIPPED = "task_step.skipped"
TASK_STEP_CANCELLED = "task_step.cancelled"
TASK_STEP_APPROVAL_REQUESTED = "task_step.approval_requested"
TASK_STEP_APPROVED = "task_step.approved"
TASK_STEP_REJECTED = "task_step.rejected"
TASK_RUN_STARTED = "task_run.started"
TASK_RUN_COMPLETED = "task_run.completed"
TASK_RUN_FAILED = "task_run.failed"
TASK_RUN_RECONCILED = "task_run.reconciled"

# Knowledge Engine (Phase 6 — §22)
KNOWLEDGE_SOURCE_CREATED = "knowledge.source.created"
KNOWLEDGE_SOURCE_UPDATED = "knowledge.source.updated"
KNOWLEDGE_SOURCE_STATUS_CHANGED = "knowledge.source.status_changed"
KNOWLEDGE_SOURCE_DELETED = "knowledge.source.deleted"
KNOWLEDGE_DOCUMENT_CREATED = "knowledge.document.created"
KNOWLEDGE_DOCUMENT_UPLOADED = "knowledge.document.uploaded"
KNOWLEDGE_DOCUMENT_STATUS_CHANGED = "knowledge.document.status_changed"
KNOWLEDGE_DOCUMENT_REINDEXED = "knowledge.document.reindexed"
KNOWLEDGE_DOCUMENT_DELETED = "knowledge.document.deleted"
KNOWLEDGE_RETRIEVE = "knowledge.retrieve"
KNOWLEDGE_CRAWL_COMPLETED = "knowledge.crawl_completed"
AI_EMBED = "ai.embed"
