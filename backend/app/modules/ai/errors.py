"""Typed AI error taxonomy (plan §4.23).

Every failure originating from the AI module carries a stable machine code and
an http_status so routers can map it to an API response without leaking
internals. Codes double as the `error_code` stored on `usage_records`.
"""

from __future__ import annotations

from typing import Any


class AIError(Exception):
    """Base class for all AI module errors.

    `code` is a stable machine-readable identifier (UI error IDs, UIUX-18);
    `message` is a safe, human-readable message that never contains internals;
    `http_status` is the recommended API status code.
    """

    code: str = "AI_ERROR"
    http_status: int = 500

    def __init__(self, message: str, *, code: str | None = None) -> None:
        if code is not None:
            self.code = code
        super().__init__(message)
        self.message = message

    def as_dict(self) -> dict[str, Any]:
        """Serializable payload for API error responses."""
        return {"code": self.code, "message": self.message}


class AIProviderNotConfiguredError(AIError):
    """A provider was requested but has no credentials / is not enabled."""

    code = "AI_PROVIDER_NOT_CONFIGURED"
    http_status = 503


class AIProviderError(AIError):
    """The provider returned an error that is not retryable by itself."""

    code = "AI_PROVIDER_ERROR"
    http_status = 502


class AITimeoutError(AIError):
    """A provider call exceeded the configured timeout."""

    code = "AI_TIMEOUT"
    http_status = 504


class AIRateLimitError(AIError):
    """The provider rate-limited the request (transient, retryable)."""

    code = "AI_RATE_LIMIT"
    http_status = 429


class AIBudgetExceededError(AIError):
    """Host cost/limit enforcement stopped the request (SEC-11, TR-02)."""

    code = "AI_BUDGET_EXCEEDED"
    http_status = 429


class AIStatusBlockedError(AIError):
    """The employee is not ACTIVE (DRAFT/PAUSED/DISABLED/ARCHIVED)."""

    code = "AI_STATUS_BLOCKED"
    http_status = 409


class AIPolicyDeniedError(AIError):
    """Backend policy forbids the requested operation (EMP-02)."""

    code = "AI_POLICY_DENIED"
    http_status = 403


class AIValidationError(AIError):
    """Bad request shape (config, model, context, or input validation)."""

    code = "AI_VALIDATION_ERROR"
    http_status = 400


class AIUnknownModelError(AIValidationError):
    """A model/provider pair is not present in the model registry."""

    code = "AI_UNKNOWN_MODEL"


class AIUsageError(AIError):
    """Usage metering failed; the operation must NOT be treated as a success."""

    code = "AI_USAGE_ERROR"
    http_status = 500


class AINotImplementedError(AIError):
    """A gateway operation is a contract stub deferred to a later phase."""

    code = "AI_NOT_IMPLEMENTED"
    http_status = 501


class AIPlannerError(AIError):
    """A planner generation/parse failure (Phase 5 — malformed model output)."""

    code = "AI_PLANNER_ERROR"
    http_status = 422


__all__ = [
    "AIRateLimitError",
    "AIBudgetExceededError",
    "AIError",
    "AINotImplementedError",
    "AIPlannerError",
    "AIPolicyDeniedError",
    "AIProviderError",
    "AIProviderNotConfiguredError",
    "AIStatusBlockedError",
    "AITimeoutError",
    "AIUnknownModelError",
    "AIUsageError",
    "AIValidationError",
]
