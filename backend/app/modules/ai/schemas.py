"""AI module API schemas (plan §4.30: usage reads, effective policy, config,
models catalog, and the dev-only echo)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ModelOptionRead(BaseModel):
    """A model available through the gateway (public catalog, no secrets)."""

    key: str
    provider: str
    context_window: int
    input_cost_per_1k: str
    output_cost_per_1k: str
    supports: list[str]


class EffectivePolicyRead(BaseModel):
    organization_id: int
    employee_id: int
    skills: list[str]
    tools: list[str]
    permissions: list[str]
    high_risk_tools: list[str]
    capabilities: list[str]
    decision_allowed: bool
    decision_reason: str | None = None


class AIEchoRequest(BaseModel):
    """Dev-only echo input (validates wiring; never reaches a provider)."""

    prompt: str = Field(min_length=0, max_length=4_000)


class AIEchoResult(BaseModel):
    """Validated config + context assembly echo (no provider I/O)."""

    provider: str
    model: str
    temperature: float
    max_tokens_per_request: int
    max_tokens_per_run: int
    max_retries: int
    timeout_seconds: int
    daily_budget_usd: float
    estimated_context_tokens: int
    context_characters: int
    operation: str


class UsageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    ai_employee_id: int | None
    user_id: int | None
    provider: str
    model: str
    operation: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: int
    estimated_cost_usd: Decimal
    request_id: str
    status: str
    error_code: str | None
    created_at: datetime


class DailyBudgetRead(BaseModel):
    organization_id: int
    organization_daily_budget_usd: float
    organization_spent_today_usd: float
    daily_budget_usd: float
    spent_today_usd: float
    remaining_today_usd: float
    employee_id: int | None = None


class AIConfigPatch(BaseModel):
    """Validated PATCH of an employee's AI configuration (AI-06, AI-08)."""

    model: str | None = None
    provider: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens_per_request: int | None = Field(default=None, ge=1)
    max_tokens_per_run: int | None = Field(default=None, ge=1)
    max_tool_calls_per_run: int | None = Field(default=None, ge=0)
    max_retries: int | None = Field(default=None, ge=0, le=5)
    timeout_seconds: int | None = Field(default=None, ge=1)
    daily_budget_usd: float | None = Field(default=None, ge=0.0)
    skills: list[str] | None = None
    agents: list[str] | None = None


__all__ = [
    "AIConfigPatch",
    "AIEchoRequest",
    "AIEchoResult",
    "DailyBudgetRead",
    "EffectivePolicyRead",
    "ModelOptionRead",
    "UsageRead",
]
