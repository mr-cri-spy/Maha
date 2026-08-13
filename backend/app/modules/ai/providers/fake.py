"""Fake provider adapter for deterministic tests and local development.

Provides a zero-network provider so the gateway, limits, context assembly, and
usage metering can be exercised end-to-end without an API key. Configurable
failure modes (timeout / rate-limit / hard error / malformed output) make
failure-path tests deterministic. Never usable as a production provider: it is
excluded by model/config validation and only reachable when an explicit
`provider=fake` configuration is supplied (tests, local scratch).
"""

from __future__ import annotations

import hashlib

from app.modules.ai import errors
from app.modules.ai.providers.base import (
    ChatMessage,
    ProviderAdapter,
    ProviderResult,
    ProviderUsage,
)

# Failure-mode keys the fake adapter honors per request (also set via `.mode`).
FAIL_NONE = "none"
FAIL_TIMEOUT = "timeout"
FAIL_RATE_LIMIT = "rate_limit"
FAIL_ERROR = "error"
FAIL_MALFORMED = "malformed"

_FAKE_EMBED_DIMENSIONS = 1536
_FAKE_EMBED_MODEL = "fake-embedding"


def _fake_embed(text: str) -> list[float]:
    """Deterministic hash-based pseudo-vector (dimensions=DEFAULT_EMBED_DIMENSIONS).

    Similar texts yield near-similar vectors so SQLite tests can assert
    retrieval relevance without a provider key. Never used in production.
    """
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    vector = [
        float(byte) / 255.0 - 0.5 for byte in digest * (_FAKE_EMBED_DIMENSIONS // 32 + 1)
    ]
    return vector[:_FAKE_EMBED_DIMENSIONS]


class FakeAdapter(ProviderAdapter):
    """Deterministic, in-memory provider adapter."""

    provider_name = "fake"

    def __init__(self, mode: str = FAIL_NONE) -> None:
        self.mode = mode
        self.last_messages: list[ChatMessage] = []
        self.call_count = 0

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
        self.call_count += 1
        self.last_messages = messages

        if self.mode == FAIL_TIMEOUT:
            raise errors.AITimeoutError("fake timeout")
        if self.mode == FAIL_RATE_LIMIT:
            raise errors.AIRateLimitError("fake rate limit")
        if self.mode == FAIL_ERROR:
            raise errors.AIProviderError("fake provider failure")
        if self.mode == FAIL_MALFORMED:
            # Provider returned content that fails downstream validation
            # (non-retryable): surfaces immediately as a validation error.
            raise errors.AIValidationError(
                "Provider returned malformed content", code="AI_FAKE_MALFORMED"
            )

        input_tokens = sum(len(m.content.split()) for m in messages) + len(system.split())
        output_tokens = 24
        return ProviderResult(
            text="Echo: " + (messages[-1].content if messages else ""),
            usage=ProviderUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
                latency_ms=12,
            ),
            provider=self.provider_name,
            model=model,
            finish_reason="stop",
            meta={"mode": self.mode},
        )

    def embed(
        self,
        *,
        model: str,
        texts: list[str],
        timeout_seconds: int,  # noqa: ARG001 - fake ignores timeouts
    ) -> list[list[float]]:
        """Deterministic in-memory embeddings for tests/local (Phase 6).

        Only the dedicated `fake-embedding` model embeds; anything else
        (e.g. `fake-generator`) is an unimplemented operation, preserving the
        Phase 4 provider contract (a generator model does not embed).
        """
        if model != _FAKE_EMBED_MODEL:
            from app.modules.ai.errors import AINotImplementedError

            raise AINotImplementedError(
                f"Model '{model}' has no embed()", code="AI_EMBED_UNSUPPORTED"
            )
        if self.mode == FAIL_ERROR:
            raise errors.AIProviderError("fake provider failure")
        if self.mode == FAIL_RATE_LIMIT:
            raise errors.AIRateLimitError("fake rate limit")
        if self.mode == FAIL_TIMEOUT:
            raise errors.AITimeoutError("fake timeout")
        return [_fake_embed(text) for text in texts]


__all__ = [
    "FAIL_ERROR",
    "FAIL_MALFORMED",
    "FAIL_NONE",
    "FAIL_RATE_LIMIT",
    "FAIL_TIMEOUT",
    "FakeAdapter",
    "_fake_embed",
]
