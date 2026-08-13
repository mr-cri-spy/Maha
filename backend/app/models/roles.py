"""Organization roles (D-AUTH). Stored as plain strings in the DB."""

OWNER = "OWNER"
ADMIN = "ADMIN"
MANAGER = "MANAGER"
MEMBER = "MEMBER"
VIEWER = "VIEWER"

# Higher roles imply lower ones for permission checks.
ROLE_LEVELS = {VIEWER: 0, MEMBER: 1, MANAGER: 2, ADMIN: 3, OWNER: 4}
ALL_ROLES = frozenset(ROLE_LEVELS)


def is_valid_role(role: str) -> bool:
    """Return True when `role` is one of the known organization roles."""
    return role in ROLE_LEVELS


def has_role(required: str, actual: str) -> bool:
    """Return True when `actual` meets or exceeds `required` on the role ladder."""
    return ROLE_LEVELS.get(actual, -1) >= ROLE_LEVELS.get(required, -1)
