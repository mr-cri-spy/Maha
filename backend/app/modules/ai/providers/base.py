"""Provider abstraction — the minimal surface every provider adapter satisfies.

The AI Gateway owns provider/model selection, request validation, token limits,
timeout, retry, usage capture, cost estimation, and error normalization. A
ProviderAdapter therefore only translates a normalized request into a provider
call and back into a normalized response; it contains NO business or
authorization logic (per the approved Phase 4 specification).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ChatMessage:
    """A normalized chat message (role + content)."""

    role: str  # "system" | "user" | "assistant" | "tool" (reserved, no tools yet)
    content: str

    @classmethod
    def system(cls, content: str) -> ChatMessage:
        return cls(role="system", content=content)

    @classmethod
    def user(cls, content: str) -> ChatMessage:
        return cls(role="user", content=content)


@dataclass
class ProviderUsage:
    """Token + latency metering as reported by the provider (AI-03)."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    latency_ms: int = 0


@dataclass
class ProviderResult:
    """A normalized provider response."""

    text: str
    usage: ProviderUsage
    provider: str
    model: str
    finish_reason: str | None = None
    # Non-secret provider-side metadata for diagnostics/observability.
    meta: dict = field(default_factory=dict)


class ProviderAdapter(ABC):
    """Interface implemented by each provider connector (AI-01).

    Adapters must be free of tenant, policy, approval, budget, and audit logic.
    All of that lives in the Gateway / runtime. Adapters assume an already
    configured credential store (injected at construction).
    """

    provider_name: str

    @abstractmethod
    def generate(
        self,
        *,
        model: str,
        system: str,
        messages: list[ChatMessage],
        temperature: float,
        max_tokens: int,
        timeout_seconds: int,
    ) -> ProviderResult:
        """Generate a completion. Raises typed `app.modules.ai.errors`.

        `system` is the assembled platform+employee system text (backend-safe);
        `messages` are the user/context turns. Adapters map provider-specific
        failures to the AI error taxonomy (timeout/rate-limit/provider error).
        """

    def embed(
        self,
        *,
        model: str,
        texts: list[str],
        timeout_seconds: int,
    ) -> list[list[float]]:
        """Return embeddings. Default: not implemented for this provider."""
        from app.modules.ai.errors import AINotImplementedError

        raise AINotImplementedError(f"Provider '{self.provider_name}' has no embed()")

    def stream_generate(
        self,
        *,
        model: str,
        system: str,
        messages: list[ChatMessage],
        temperature: float,
        max_tokens: int,
        timeout_seconds: int,
    ) -> object:
        """Stream completion deltas (async iterator). Default: not implemented.

        No SSE endpoint ships in Phase 4 (D-05); this establishes the streaming
        contract for Phase 7. Returns an async-iterable of text deltas.
        """
        from app.modules.ai.errors import AINotImplementedError

        raise AINotImplementedError(
            f"Provider '{self.provider_name}' has no stream_generate()"
        )


__all__ = ["ChatMessage", "ProviderAdapter", "ProviderResult", "ProviderUsage"]
