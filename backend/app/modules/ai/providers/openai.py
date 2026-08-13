"""OpenAI provider adapter (Phase 4 production provider; AI-01, O-P4-PROVIDERS).

Translates the normalized provider interface into the OpenAI Chat Completions
API and maps provider failures onto the AI error taxonomy. No business logic —
all limits, retries, usage capture, and cost estimation live in the Gateway.
Credentials are injected at construction from backend settings/secret manager
and are never exposed to models or returned to callers (AI-07).
"""

from __future__ import annotations

import time

from app.modules.ai import errors
from app.modules.ai.providers.base import (
    ChatMessage,
    ProviderAdapter,
    ProviderResult,
    ProviderUsage,
)
from config.logging import get_logger

logger = get_logger(__name__)


class OpenAIAdapter(ProviderAdapter):
    """Chat Completions adapter for OpenAI."""

    provider_name = "openai"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    # --- helpers -------------------------------------------------------------
    def _client(self) -> object:
        """Return a lazily-created client; constructor exists only when key set."""
        try:
            from openai import OpenAI
        except ImportError:  # pragma: no cover - SDK is a declared dependency
            raise errors.AIProviderNotConfiguredError(
                "OpenAI SDK not installed", code="AI_OPENAI_SDK_MISSING"
            ) from None
        if not self._api_key:
            raise errors.AIProviderNotConfiguredError(
                "OpenAI API key is not configured", code="AI_OPENAI_KEY_MISSING"
            )
        return OpenAI(api_key=self._api_key)

    @staticmethod
    def _to_openai_messages(system: str, messages: list[ChatMessage]) -> list[dict]:
        """Serialize the normalized messages for the Chat Completions API."""
        # A single system message front-loads the platform+employee text; the
        # remaining messages are sent with their native roles.
        result: list[dict] = [{"role": "system", "content": system}]
        for message in messages:
            result.append({"role": message.role, "content": message.content})
        return result

    # --- generate ------------------------------------------------------------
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
        client = self._client()
        started = time.monotonic()
        try:
            response = client.chat.completions.create(  # type: ignore[attr-defined]
                model=model,
                messages=self._to_openai_messages(system, messages),
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise self._map_error(exc) from exc
        finally:
            latency_ms = int((time.monotonic() - started) * 1000)

        choice = response.choices[0] if response.choices else None
        text = (choice.message.content or "") if choice is not None else ""
        usage = response.usage
        return ProviderResult(
            text=text,
            usage=ProviderUsage(
                input_tokens=getattr(usage, "prompt_tokens", 0) if usage else 0,
                output_tokens=getattr(usage, "completion_tokens", 0) if usage else 0,
                total_tokens=getattr(usage, "total_tokens", 0) if usage else 0,
                latency_ms=latency_ms,
            ),
            provider=self.provider_name,
            model=model,
            finish_reason=getattr(choice, "finish_reason", None) if choice else None,
            meta={"endpoint": "chat.completions"},
        )

    # --- embed ---------------------------------------------------------------
    def embed(
        self,
        *,
        model: str,
        texts: list[str],
        timeout_seconds: int,
    ) -> list[list[float]]:
        """Return dense embeddings via the OpenAI Embeddings API (Phase 6)."""
        client = self._client()
        try:
            response = client.embeddings.create(  # type: ignore[attr-defined]
                model=model,
                input=texts,
                timeout=timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise self._map_error(exc) from exc
        data = list(response.data)
        data.sort(key=lambda item: item.index)  # preserve input order
        return [list(item.embedding) for item in data]

    # --- error mapping -------------------------------------------------------
    @staticmethod
    def _map_error(exc: Exception) -> errors.AIError:
        """Map openai exceptions onto the AI error taxonomy."""
        from openai import (
            APIConnectionError,
            APIStatusError,
            APITimeoutError,
            AuthenticationError,
            RateLimitError,
        )

        if isinstance(exc, APITimeoutError):
            return errors.AITimeoutError("OpenAI request timed out")
        if isinstance(exc, RateLimitError):
            return errors.AIRateLimitError("OpenAI rate limit reached")
        if isinstance(exc, AuthenticationError):
            return errors.AIProviderNotConfiguredError(
                "OpenAI authentication failed", code="AI_OPENAI_AUTH_ERROR"
            )
        if isinstance(exc, APIConnectionError):
            return errors.AIProviderError(
                "Could not connect to OpenAI", code="AI_OPENAI_CONNECTION_ERROR"
            )
        if isinstance(exc, APIStatusError):
            status = getattr(exc, "status_code", None)
            if isinstance(status, int) and 400 <= status < 500:
                # Client errors (bad request, invalid params, content policy,
                # etc.) are deterministic — retrying them wastes budget on a
                # call that will fail identically every time (plan §4.16:
                # retry only on 429/5xx/timeout, never on 4xx validation).
                return errors.AIValidationError(
                    f"OpenAI rejected the request (status={status})",
                    code="AI_OPENAI_REQUEST_REJECTED",
                )
            return errors.AIProviderError(
                f"OpenAI API error (status={status})", code="AI_OPENAI_API_ERROR"
            )
        return errors.AIProviderError("Unexpected OpenAI error", code="AI_OPENAI_ERROR")


__all__ = ["OpenAIAdapter"]
