"""AI Gateway — the provider-independent operation surface (plan §5.6, AI-01).

The Gateway owns: provider/model selection, request validation, token limits,
timeout, retry policy, usage capture, cost estimation, normalized responses,
and error normalization. It contains NO business/authorization logic (that is
the runtime + PolicyComputer's job). Application code calls `generate()` etc.
through this single surface and never touches provider SDKs directly.
"""

from __future__ import annotations

import random
import time
import uuid
from dataclasses import asdict, dataclass, field
from decimal import Decimal

from app.modules.ai import errors
from app.modules.ai.providers.base import (
    ChatMessage,
    ProviderAdapter,
    ProviderResult,
    ProviderUsage,
)
from app.modules.ai.registry import (
    MODEL_REGISTRY,
    OP_EMBED,
    ModelSpec,
    estimate_cost_usd,
    get_model_for_provider,
)
from config.logging import get_logger

logger = get_logger(__name__)

# Transient errors worth retrying (bounded by max_retries and backoff).
_RETRYABLE = (
    errors.AITimeoutError,
    errors.AIRateLimitError,
    errors.AIProviderError,
)


@dataclass
class GatewayRequest:
    """Normalized request to the gateway."""

    operation: str
    provider: str
    model: str
    system: str
    messages: list[ChatMessage]
    temperature: float = 0.7
    max_tokens: int = 1024
    timeout_seconds: int = 60
    max_retries: int = 2
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)


@dataclass
class GatewayResult:
    """Normalized, metered result."""

    text: str
    operation: str
    provider: str
    model: str
    usage: ProviderUsage
    estimated_cost_usd: Decimal
    request_id: str
    finish_reason: str | None = None
    meta: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        """Serializable representation (safe; no secrets)."""
        payload = asdict(self)
        payload["estimated_cost_usd"] = str(self.estimated_cost_usd)
        return payload


class AIGateway:
    """Provider-independent gateway for AI operations."""

    def __init__(
        self,
        adapters: dict[str, ProviderAdapter],
        registry: dict[str, ModelSpec] = MODEL_REGISTRY,
    ) -> None:
        self._adapters = adapters
        self._registry = registry

    def available_providers(self) -> list[str]:
        """Provider names with a registered adapter."""
        return sorted(self._adapters)

    def has_provider(self, provider: str) -> bool:
        return provider in self._adapters

    def _adapter(self, provider: str) -> ProviderAdapter:
        adapter = self._adapters.get(provider)
        if adapter is None:
            raise errors.AIProviderNotConfiguredError(
                f"Provider '{provider}' is not available",
                code="AI_PROVIDER_UNAVAILABLE",
            )
        return adapter

    @staticmethod
    def _spec_for(provider: str, model: str) -> ModelSpec:
        return get_model_for_provider(provider, model)

    def _enforce_request_limits(
        self,
        request: GatewayRequest,
        spec: ModelSpec,
        *,
        max_tokens_per_request: int | None = None,
    ) -> None:
        """Enforce per-request token/timeout preconditions before calling out."""
        if spec.provider not in self._adapters:
            raise errors.AIProviderNotConfiguredError(
                f"Provider '{spec.provider}' is not configured",
                code="AI_PROVIDER_NOT_CONFIGURED",
            )
        if request.max_tokens <= 0:
            raise errors.AIValidationError("max_tokens must be positive")
        requested = max_tokens_per_request if max_tokens_per_request else request.max_tokens
        cap = min(requested, spec.context_window)
        # NOTE: effective cap is enforced downstream by the provider via the
        # passed max_tokens; here we reject requests that would exceed the
        # caller's declared budget outright (host-side token-limit control).
        if request.max_tokens > cap:
            raise errors.AIBudgetExceededError(
                f"max_tokens={request.max_tokens} exceeds allowed limit {cap}",
                code="AI_TOKEN_LIMIT_EXCEEDED",
            )
        if request.timeout_seconds <= 0:
            raise errors.AIValidationError("timeout must be positive")
        if request.temperature < 0 or request.temperature > 2:
            raise errors.AIValidationError("temperature must be within [0, 2]")

    def generate(
        self,
        request: GatewayRequest,
        *,
        max_tokens_per_request: int | None = None,
    ) -> GatewayResult:
        """Run a generate() operation with timeout + bounded retry + metering."""
        spec = self._spec_for(request.provider, request.model)
        self._enforce_request_limits(
            request, spec, max_tokens_per_request=max_tokens_per_request
        )
        adapter = self._adapter(spec.provider)

        attempt = 0
        max_attempts = request.max_retries + 1
        last_error: errors.AIError | None = None
        while attempt < max_attempts:
            if attempt > 0:
                self._sleep_backoff(attempt, request.max_retries)
            try:
                started = time.monotonic()
                result: ProviderResult = adapter.generate(
                    model=request.model,
                    system=request.system,
                    messages=request.messages,
                    temperature=request.temperature,
                    max_tokens=request.max_tokens,
                    timeout_seconds=request.timeout_seconds,
                )
            except _RETRYABLE as exc:
                last_error = exc
                attempt += 1
                logger.warning(
                    "ai.gateway.retry",
                    extra={
                        "operation": request.operation,
                        "provider": spec.provider,
                        "model": request.model,
                        "attempt": attempt,
                        "error_code": exc.code,
                    },
                )
                continue
            # Non-retryable (validation, not-configured, unknown model) surface.
            result_usage = (
                result.usage
                if isinstance(result.usage, ProviderUsage)
                else ProviderUsage()
            )
            return GatewayResult(
                text=result.text,
                operation=request.operation,
                provider=result.provider or spec.provider,
                model=request.model,
                usage=result_usage,
                estimated_cost_usd=estimate_cost_usd(
                    spec,
                    input_tokens=result_usage.input_tokens,
                    output_tokens=result_usage.output_tokens,
                ),
                request_id=request.request_id,
                finish_reason=result.finish_reason,
                meta={**result.meta, "latency_ms": int((time.monotonic() - started) * 1000)},
            )

        assert last_error is not None
        raise last_error

    def embed(
        self,
        *,
        provider: str,
        model: str,
        texts: list[str],
        timeout_seconds: int,
        max_retries: int = 2,
    ) -> list[list[float]]:
        """Embed texts via the chosen provider (Phase 6 knowledge; plan §12).

        Full middleware chain:
        1. Registry lookup + OP_EMBED capability check.
        2. Batch semantics (bounded batches, one provider call per batch) with
           per-batch timeout + bounded retry on transient errors.
        3. Returns one `list[float]` per input text (index-aligned).

        Metering/limits/usage capture happen in the caller (runtime / embedding
        service) which holds the session and budget ledger — this gateway method
        stays provider-bound and DB-free, matching `Runtime`/`PlannerService`.
        """
        spec = self._spec_for(provider, model)
        if OP_EMBED not in spec.capabilities:
            # A model with no embed capability is an unimplemented operation
            # (matches Phase 4's provider-level contract).
            raise errors.AINotImplementedError(
                f"Model '{model}' does not support embedding",
                code="AI_EMBED_UNSUPPORTED",
            )
        if not texts:
            return []
        adapter = self._adapter(spec.provider)

        results: list[list[float]] = []
        for offset in range(0, len(texts), 128):
            batch = texts[offset : offset + 128]
            attempt = 0
            max_attempts = max_retries + 1
            last_error: errors.AIError | None = None
            while attempt < max_attempts:
                if attempt > 0:
                    self._sleep_backoff(attempt, max_retries)
                try:
                    batch_result = adapter.embed(
                        model=model,
                        texts=batch,
                        timeout_seconds=timeout_seconds,
                    )
                    break
                except _RETRYABLE as exc:
                    last_error = exc
                    attempt += 1
                    logger.warning(
                        "ai.gateway.embed_retry",
                        extra={
                            "provider": spec.provider,
                            "model": model,
                            "batch_offset": offset,
                            "attempt": attempt,
                            "error_code": exc.code,
                        },
                    )
                    continue
            else:
                assert last_error is not None
                raise last_error
            results.extend(batch_result)
        return results

    def stream_generate(self, request: GatewayRequest) -> object:
        """Return the provider's async streaming iterator (Phase 7 contract)."""
        spec = self._spec_for(request.provider, request.model)
        adapter = self._adapter(spec.provider)
        return adapter.stream_generate(
            model=request.model,
            system=request.system,
            messages=request.messages,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            timeout_seconds=request.timeout_seconds,
        )

    @staticmethod
    def _sleep_backoff(attempt: int, max_retries: int) -> None:
        """Bounded exponential backoff with jitter (SEC-11, TR-07)."""
        if max_retries <= 0:
            return
        backoff = min(1.0 * (2 ** (attempt - 1)), 8.0)
        jitter = random.uniform(0.0, backoff * 0.1)
        time.sleep(backoff + jitter)


__all__ = ["AIGateway", "GatewayRequest", "GatewayResult"]
