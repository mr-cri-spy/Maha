"""Controlled value sets for Phase 3 business data (DB CHECK-backed).

Each tuple drives both the database CHECK constraints (models + migrations)
and Pydantic validation (schemas), so a single definition is the source of
truth for stable controlled values (O-P3-TYPES).
"""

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
