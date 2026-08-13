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
