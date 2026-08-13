"""Employee AI runtime configuration (plan §4.5, §4.10, §4.19).

The `configuration` JSONB on `ai_employees` is validated against these schemas
before write. A configuration only *describes* capability and limits — it never
grants execution authority (the core Phase 4 invariant, plan §3).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.modules.ai import errors
from app.modules.ai.registry import PROVIDERS, get_model_for_provider
from config.settings import get_settings

# Approved D-LIMITS defaults (O-P4-BUDGET).
DEFAULT_MAX_TOOL_CALLS = 30
DEFAULT_MAX_RETRIES = 2
DEFAULT_TIMEOUT_SECONDS = 60
DEFAULT_MAX_TOKENS_PER_RUN = 10_000
DEFAULT_MAX_TOKENS_PER_REQUEST = 2_048
DEFAULT_DAILY_BUDGET = 5.00

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_PROVIDER = "openai"


class AIEmployeeConfig(BaseModel):
    """Projection of the AI employee's runtime configuration."""

    model: str = DEFAULT_MODEL
    provider: str = DEFAULT_PROVIDER
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens_per_request: int = Field(
        default=DEFAULT_MAX_TOKENS_PER_REQUEST, ge=1
    )
    max_tokens_per_run: int = Field(default=DEFAULT_MAX_TOKENS_PER_RUN, ge=1)
    max_tool_calls_per_run: int = Field(
        default=DEFAULT_MAX_TOOL_CALLS, ge=0
    )
    max_retries: int = Field(default=DEFAULT_MAX_RETRIES, ge=0, le=5)
    timeout_seconds: int = Field(default=DEFAULT_TIMEOUT_SECONDS, ge=1)
    daily_budget_usd: float = Field(default=DEFAULT_DAILY_BUDGET, ge=0.0)
    # Reserved for later phases; declared but never executed now.
    skills: list[str] = Field(default_factory=list)
    agents: list[str] = Field(default_factory=list)

    @field_validator("skills", "agents")
    @classmethod
    def _lists_are_bounded(cls, values: list[str]) -> list[str]:
        for entry in values:
            if not isinstance(entry, str) or len(entry) > 120:
                raise errors.AIValidationError("Config list entries must be short strings")
        return values

    def validate_provider_model(self) -> None:
        """Fail fast if the provider/model pair is unknown or provider disabled."""
        if self.provider not in PROVIDERS:
            raise errors.AIValidationError(f"Unknown provider: {self.provider}")
        get_model_for_provider(self.provider, self.model)

    @classmethod
    def from_employee(cls, employee: Any) -> AIEmployeeConfig:
        """Build the effective config by overlaying employee JSONB over defaults.

        `employee` is an `AIEmployee` row; only the `configuration` dict field
        is read. Unknown keys are ignored (forward-compatible) while known keys
        that fail schema validation raise a typed error.
        """
        configuration: dict[str, Any] = dict(employee.configuration or {})
        # Nested overrides are flattened into the effective config.
        known_keys = {
            "model",
            "provider",
            "temperature",
            "max_tokens_per_request",
            "max_tokens_per_run",
            "max_tool_calls_per_run",
            "max_retries",
            "timeout_seconds",
            "daily_budget_usd",
            "skills",
            "agents",
        }
        overlay: dict[str, Any] = {}
        model_value = configuration.get("model")
        limits_value = configuration.get("limits")
        flat = model_value if isinstance(model_value, dict) else {}
        limits = limits_value if isinstance(limits_value, dict) else {}
        for key in known_keys:
            if key in configuration:
                overlay[key] = configuration[key]
        for key in ("model", "temperature"):
            if key in flat:
                overlay[key] = flat[key]
        for key in (
            "max_tokens_per_request",
            "max_tokens_per_run",
            "max_tool_calls_per_run",
            "max_retries",
            "timeout_seconds",
            "daily_budget_usd",
        ):
            if key in limits:
                overlay[key] = limits[key]
        try:
            config = cls.model_validate({**cls().model_dump(), **overlay})
        except errors.AIValidationError:
            raise
        except Exception as exc:  # noqa: BLE001 - pydantic ValidationError
            raise errors.AIValidationError("Invalid AI configuration") from exc
        # Apply org/system defaults where not overridden.
        settings = get_settings()
        if settings.ai_default_provider:
            config.provider = overlay.get("provider", settings.ai_default_provider)
        if settings.ai_default_model:
            config.model = overlay.get("model", settings.ai_default_model)
        config.validate_provider_model()
        return config


__all__ = [
    "AIEmployeeConfig",
    "DEFAULT_DAILY_BUDGET",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_MAX_TOKENS_PER_REQUEST",
    "DEFAULT_MAX_TOKENS_PER_RUN",
    "DEFAULT_MAX_TOOL_CALLS",
    "DEFAULT_MODEL",
    "DEFAULT_PROVIDER",
    "DEFAULT_TIMEOUT_SECONDS",
]
