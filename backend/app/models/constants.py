"""Controlled value sets for Phase 3 business data (DB CHECK-backed).

Each tuple drives both the database CHECK constraints (models + migrations)
and Pydantic validation (schemas), so a single definition is the source of
truth for stable controlled values (O-P3-TYPES).
"""

TASK_PRIORITIES: tuple[str, ...] = ("LOW", "MEDIUM", "HIGH", "URGENT")

# Task engine (Phase 5) — controlled values, DB CHECK-backed.
PLAN_STATUSES: tuple[str, ...] = ("DRAFT", "APPROVED", "REJECTED", "SUPERSEDED")
# Job progress of plan GENERATION — deliberately NOT a lifecycle state. A plan
# stays DRAFT until a human approves; generation success/failure only moves
# this column (§5, §15).
GENERATION_STATUSES: tuple[str, ...] = ("PENDING", "GENERATING", "COMPLETED", "FAILED")
TASK_STATUSES: tuple[str, ...] = (
    "PLANNED",
    "QUEUED",
    "RUNNING",
    "WAITING_APPROVAL",
    "DEFERRED",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
)
TASK_STEP_STATUSES: tuple[str, ...] = (
    "PENDING",
    "RUNNING",
    "WAITING_APPROVAL",
    "APPROVED",
    "COMPLETED",
    "FAILED",
    "SKIPPED",
    "CANCELLED",
)
TASK_RUN_STATUSES: tuple[str, ...] = ("QUEUED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED")
TASK_TYPES: tuple[str, ...] = ("GENERATION", "ACTION")
ACTION_TYPES: tuple[str, ...] = ("ai_generate", "controlled_action")
EXECUTION_GATES: tuple[str, ...] = ("AUTO", "APPROVAL", "DENIED")
RUN_TRIGGERS: tuple[str, ...] = ("MANUAL", "RETRY", "PLAN_START")
APPROVAL_DECISIONS: tuple[str, ...] = ("APPROVED", "REJECTED",)

EMPLOYEE_TYPES: tuple[str, ...] = ("MARKETING",)
EMPLOYEE_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "ACTIVE",
    "PAUSED",
    "DISABLED",
    "ARCHIVED",
)
AUTONOMY_LEVELS: tuple[int, ...] = (1, 2, 3)  # L1 assistant / L2 approval / L3 autonomous

RISK_LEVELS: tuple[str, ...] = ("LOW", "MEDIUM", "HIGH", "CRITICAL")  # TOOL-04
PERMISSION_TYPES: tuple[str, ...] = ("AUTO", "APPROVAL", "MANUAL", "DENIED")

GOAL_STATUSES: tuple[str, ...] = ("DRAFT", "ACTIVE", "PAUSED", "COMPLETED", "CANCELLED")
GOAL_PRIORITIES: tuple[str, ...] = ("LOW", "MEDIUM", "HIGH", "URGENT")
GOAL_SOURCES: tuple[str, ...] = ("MANUAL", "AI", "CHAT", "IMPORTED")

MEMBER_ROLES: tuple[str, ...] = ("OWNER", "ADMIN", "MANAGER", "MEMBER", "VIEWER")

# Usage metering lifecycle (Phase 4 AI Gateway; review decision 2).
#
# Semantics (backend-enforced):
#   ok      — the provider call completed successfully.
#   failed  — the provider call reached the provider but failed.
#   budget  — a provider operation was actually stopped/terminated because of
#             budget enforcement. In Phase 4 all budget gates fire BEFORE any
#             provider I/O (a pre-flight denial writes NO usage record and is
#             audited as AI_BUDGET_STOPPED instead), so no Phase 4 path emits
#             this status; it is reserved for when mid-flight budget stops
#             exist (streaming/execution in later phases).
USAGE_STATUSES: tuple[str, ...] = ("ok", "failed", "blocked", "denied", "budget")

# Organization-wide daily AI budget ceiling (review decision 1). Default for
# organizations that have not been configured; must be >= 0 (0 = disabled).
DEFAULT_ORG_DAILY_AI_BUDGET: float = 25.0

# Phase 5 task-engine caps (D-PH5-DEPTH). Bounds the planner output and the
# runtime walk; enforced at plan-validation time and by the worker.
MAX_TASKS_PER_PLAN: int = 50
MAX_STEPS_PER_TASK: int = 50
MAX_DEPENDS_ON: int = 50

# Worker lease: a RUNNING run whose lease lapsed is stale (crash) and can be
# reconciled to FAILED (RUN_STALE). Mirrors the Celery soft-time-limit margin
# (workers/celery_app.py task_soft_time_limit=540s) plus grace.
LEASE_STALE_SECONDS: int = 600

# Knowledge engine (Phase 6) — controlled values, DB CHECK-backed.
KNOWLEDGE_SOURCE_TYPES: tuple[str, ...] = ("WEBSITE", "UPLOAD")
KNOWLEDGE_SOURCE_STATUSES: tuple[str, ...] = ("DRAFT", "ACTIVE", "DISABLED", "ARCHIVED")
KNOWLEDGE_DOCUMENT_TYPES: tuple[str, ...] = ("PDF", "DOCX", "XLSX", "TXT", "MD", "HTML", "URL")
# Ingestion JOB progress on the document row (mirror of `plans.generation_status`),
# never a lifecycle confusion — READY/FAILED describe job outcome only.
KNOWLEDGE_INGESTION_STATUSES: tuple[str, ...] = (
    "PENDING",
    "PROCESSING",
    "READY",
    "FAILED",
    "REINDEXING",
    "DELETING",
)
KNOWLEDGE_CHUNK_STATUSES: tuple[str, ...] = ("ACTIVE", "SUPERSEDED")

# Phase 6 ingestion bounds (SEC-11): a single document cannot exorbitantly
# drain the org embedding budget. Measured in tokens / chunk count.
DEFAULT_CHUNK_SIZE_TOKENS: int = 800
DEFAULT_CHUNK_OVERLAP_TOKENS: int = 120
MAX_CHUNKS_PER_DOC: int = 2_000
MAX_DOC_TOKENS: int = 200_000
MAX_UPLOAD_BYTES: int = 20 * 1024 * 1024
MAX_CRAWL_PAGES: int = 25
MAX_CRAWL_DEPTH: int = 2
EMBED_BATCH_SIZE: int = 128
DEFAULT_EMBED_MODEL: str = "text-embedding-3-small"
DEFAULT_EMBED_DIMENSIONS: int = 1536
