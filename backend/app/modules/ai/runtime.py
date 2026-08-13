"""AI Employee Runtime (plan §5.6, §4.8; MODEL -> CONTEXT -> POLICY -> EXECUTION).

The runtime is the ONLY entry point from application code into the gateway for
an employee-bound operation. It enforces, in order:

1. Employee status gate (ACTIVE only; AI-05) — inactive employees never reach a
   provider.
2. Configuration validation (provider/model must be known; AI-06).
3. Context assembly (business + goals projection, token-budgeted) + token caps.
4. POLICY check (read-only generation is permitted for an ACTIVE employee; a
   HIGH/CRITICAL tool policy remains DENIED, review decision 3).
5. Limits preflight — atomic budget reservation against the org-wide ceiling
   AND the employee ceiling (review decision 1). A denial is audited as
   AI_BUDGET_STOPPED with NO usage record (review decision 2).
6. Gateway call (bounded timeout + retry).
7. Usage capture ALWAYS (status 'ok' on success, 'failed' on provider failure)
   + reservation release. A successful response is NEVER labeled 'budget'.
8. Normalized result returned.

In Phase 4 the runtime exposes `generate()` (a read-only intelligence action)
only. Turn chat (streaming) and any execution path are NOT wired — they are
future phase seams (plan §4.8, §5.12).
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.models.employee import AIEmployee
from app.modules.ai import errors
from app.modules.ai.config_service import AIConfigService
from app.modules.ai.context import ContextBuilder
from app.modules.ai.gateway import AIGateway, GatewayRequest, GatewayResult
from app.modules.ai.limits import LimitsEngine
from app.modules.ai.policy import PolicyComputer
from app.modules.ai.prompts import PromptAssembler
from app.modules.ai.providers.base import ChatMessage, ProviderUsage
from app.modules.ai.registry import estimate_cost_usd, get_model_for_provider
from app.modules.ai.usage import UsageRecorder
from app.modules.audit import events
from app.modules.audit.service import record_audit
from config.logging import get_logger

logger = get_logger(__name__)

# Allowed operations exposed through the runtime in Phase 4.
_ALLOWED_OPERATIONS = ("generate",)


class RetrievalContextProvider(Protocol):
    """Optional seam pulling tenant knowledge into the context (Phase 6 §15).

    Implemented by the knowledge module (`RetrievalService`) and injected by the
    API layer so Phase 4's runtime stays knowledge-free while an operation that
    builds business context can append a bounded, DATA-only knowledge section.
    """

    def retrieve(
        self,
        *,
        organization_id: int,
        query: str,
        k: int,
        min_score: float = 0.0,
        source_id: int | None = None,
        document_id: int | None = None,
        user_id: int | None = None,
    ) -> object:
        """Return a RetrievalContext-like object (`retrieved` list) or raise."""


class AIEmployeeRuntime:
    """Employee-gated, policy-checked, always-metered AI operation entry."""

    def __init__(
        self,
        db: Session,
        gateway: AIGateway,
        *,
        config_service: AIConfigService | None = None,
        context_builder: ContextBuilder | None = None,
        assembler: PromptAssembler | None = None,
        limits: LimitsEngine | None = None,
        policy: PolicyComputer | None = None,
        usage: UsageRecorder | None = None,
        retrieval: RetrievalContextProvider | None = None,
        knowledge_enabled: bool = True,
        knowledge_k: int = 5,
    ) -> None:
        self._db = db
        self._gateway = gateway
        self._config = config_service or AIConfigService(db)
        self._context = context_builder or ContextBuilder(db)
        self._assembler = assembler or PromptAssembler()
        self._limits = limits or LimitsEngine(db)
        self._policy = policy or PolicyComputer(db)
        self._usage = usage or UsageRecorder(db)
        self._retrieval = retrieval
        self._knowledge_enabled = knowledge_enabled
        self._knowledge_k = knowledge_k

    # --- internals -----------------------------------------------------------
    def _audit_denied(
        self,
        *,
        action: str,
        organization_id: int,
        employee_id: int,
        user_id: int | None,
        error: errors.AIError,
    ) -> None:
        """Record a non-metered denial (status/policy/budget gate) to the audit
        trail. These gates fire before any provider call, so they never reach
        `usage_records`; the audit log is their only durable trace (plan §4.24).
        """
        record_audit(
            self._db,
            action=action,
            resource_type="ai_employee",
            resource_id=str(employee_id),
            organization_id=organization_id,
            user_id=user_id,
            outcome="denied",
            details={"employee_id": employee_id, "error_code": error.code},
        )

    def _resolve_employee(
        self, *, organization_id: int, employee_id: int, user_id: int | None
    ) -> AIEmployee:
        employee = (
            self._db.query(AIEmployee)
            .filter(
                AIEmployee.organization_id == organization_id,
                AIEmployee.id == employee_id,
            )
            .one_or_none()
        )
        if employee is None:
            raise errors.AIValidationError("Employee not found", code="AI_EMPLOYEE_NOT_FOUND")
        if employee.status != "ACTIVE":
            error = errors.AIStatusBlockedError(
                f"Employee is not ACTIVE (status={employee.status})",
                code="AI_EMPLOYEE_INACTIVE",
            )
            self._audit_denied(
                action=events.AI_STATUS_BLOCKED,
                organization_id=organization_id,
                employee_id=employee_id,
                user_id=user_id,
                error=error,
            )
            raise error
        return employee

    def _identity(self, employee: AIEmployee) -> str:
        """Build the operator-authored employee identity prompt layer."""
        parts = [employee.name or "AI employee"]
        if employee.employee_type:
            parts.append(f"Role: {employee.employee_type}")
        if employee.system_instructions:
            parts.append(f"Operating guidance:\n{employee.system_instructions}")
        if employee.personality:
            parts.append(f"Persona:\n{employee.personality}")
        return "\n".join(parts)

    # --- public operation ----------------------------------------------------
    def generate(
        self,
        *,
        organization_id: int,
        employee_id: int,
        user_request: str,
        user_id: int | None = None,
    ) -> GatewayResult:
        """Run a single-turn, read-only intelligence action for an ACTIVE employee.

        The caller (API layer) has already authenticated + authorized the user;
        this method executes the Phase 4 invariant chain and always meters usage.
        """
        # 1–2. Employee gate + effective config (validates provider/model).
        employee = self._resolve_employee(
            organization_id=organization_id, employee_id=employee_id, user_id=user_id
        )
        config = self._config.effective_config(
            organization_id=organization_id, employee_id=employee_id
        )

        # 3. Context assembly (token-budgeted; external content stays in data layers).
        business_context = self._context.build(
            organization_id=organization_id, employee_id=employee_id
        )
        retrieval_summary: dict[str, Any] | None = None
        if self._knowledge_enabled and self._retrieval is not None:
            try:
                retrieved = self._retrieval.retrieve(
                    organization_id=organization_id,
                    query=user_request,
                    k=self._knowledge_k,
                    user_id=user_id,
                )
                knowledge_context = self._context.build_knowledge(retrieved=retrieved)
                business_context.knowledge = knowledge_context.knowledge
                business_context.has_knowledge = knowledge_context.has_knowledge
                retrieval_summary = {
                    "what": "business_knowledge",
                    "count": len(knowledge_context.knowledge),
                    "model": getattr(retrieved, "model", None),
                    "reason": "runtime_context",
                    "retention": "session",
                }
            except errors.AIError:
                # Retrieval is enhancement-only: an embed/budget failure must not
                # fail the employee operation (bounded, logged, skipped).
                logger.warning(
                    "ai.runtime.retrieval_failed",
                    extra={"organization_id": organization_id, "employee_id": employee_id},
                )
        assembled = self._assembler.assemble(
            identity=self._identity(employee),
            business_context=business_context,
            user_request=user_request,
            max_context_tokens=1_200,
        )
        self._limits.assert_under_run_token_budget(
            config,
            estimated_input_tokens=assembled.estimated_input_tokens,
            output_tokens=config.max_tokens_per_request,
        )
        spec = get_model_for_provider(config.provider, config.model)
        projected_cost = estimate_cost_usd(
            spec,
            input_tokens=assembled.estimated_input_tokens,
            output_tokens=config.max_tokens_per_request,
        )

        # 5. Policy check BEFORE any budget reservation (advice only — no
        # execution grant in Phase 4). A policy denial is audited and must NOT
        # consume budget or produce a provider usage record.
        decision = self._policy.decide(
            organization_id=organization_id, employee_id=employee_id
        )
        if not decision.allowed and decision.policy and decision.policy.high_risk_tools:
            policy_error = errors.AIPolicyDeniedError(
                decision.reason or "Policy denied", code="AI_POLICY_DENIED"
            )
            self._audit_denied(
                action=events.AI_POLICY_DENIED,
                organization_id=organization_id,
                employee_id=employee_id,
                user_id=user_id,
                error=policy_error,
            )
            raise policy_error

        # 4. Limits preflight (hard-stop BEFORE any provider I/O; atomic
        # reservation against the org + employee budget ledgers). A denial here
        # is audited as AI_BUDGET_STOPPED and writes NO usage record.
        try:
            self._limits.preflight(
                config,
                organization_id=organization_id,
                employee_id=employee_id,
                estimated_cost_usd=projected_cost,
            )
        except errors.AIBudgetExceededError as exc:
            self._audit_denied(
                action=events.AI_BUDGET_STOPPED,
                organization_id=organization_id,
                employee_id=employee_id,
                user_id=user_id,
                error=exc,
            )
            raise
        # Persist the reservation BEFORE the provider call: concurrent requests
        # serialize on the ledger row lock, so two in-flight requests cannot
        # both over-spend the org ceiling (review decision 1).
        self._db.commit()

        request_id = uuid.uuid4().hex[:24]
        messages: list[ChatMessage] = assembled.messages
        usage = ProviderUsage(input_tokens=assembled.estimated_input_tokens)
        error: errors.AIError | None = None
        result: GatewayResult | None = None
        try:
            result = self._gateway.generate(
                GatewayRequest(
                    operation="generate",
                    provider=config.provider,
                    model=config.model,
                    system=assembled.system,
                    messages=messages,
                    temperature=config.temperature,
                    max_tokens=config.max_tokens_per_request,
                    timeout_seconds=config.timeout_seconds,
                    max_retries=config.max_retries,
                    request_id=request_id,
                ),
                max_tokens_per_request=config.max_tokens_per_request,
            )
            # Absorb the provider-metered usage from the gateway result.
            usage = result.usage
        except errors.AIError as exc:
            error = exc
            logger.warning(
                "ai.runtime.generate_failed",
                extra={
                    "operation": "generate",
                    "provider": config.provider,
                    "model": config.model,
                    "employee_id": employee_id,
                    "error_code": exc.code,
                },
            )
        finally:
            # 7. Usage capture ALWAYS — success or failure (AI-03). A provider
            # call that happened is 'ok' or 'failed'; the pre-flight reserve is
            # then released. Budget enforcement never relabels a successful
            # response as 'budget' (review decision 2).
            status = "ok" if error is None else "failed"
            self._usage.record(
                organization_id=organization_id,
                employee_id=employee_id,
                user_id=user_id,
                provider=config.provider,
                model=config.model,
                operation="generate",
                usage=usage,
                status=status,
                error_code=error.code if error else None,
                request_id=request_id,
                estimated_cost_usd=(
                    result.estimated_cost_usd if result else Decimal("0")
                ),
                data_sent_summary={
                    "employees": [employee_id],
                    "has_goals": business_context.has_goals,
                    **({"knowledge": retrieval_summary} if retrieval_summary else {}),
                },
            )
            self._limits.settle(
                organization_id=organization_id,
                employee_id=employee_id,
                amount=projected_cost,
            )
            # Persist the reservation release so the ledger reflects committed
            # spend only (foots with the reservation commit above).
            self._db.commit()

        if error is not None:
            raise error

        # 8. Return the completed, successful result (no post-hoc budget label).
        assert result is not None
        return result


__all__ = ["AIEmployeeRuntime"]
