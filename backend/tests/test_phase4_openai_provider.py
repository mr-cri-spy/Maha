"""OpenAI adapter error-mapping tests (plan §4.16: retry only on 429/5xx/timeout).

These exercise `OpenAIAdapter._map_error` directly against real `openai` SDK
exception shapes — no network calls, no API key required.
"""

from __future__ import annotations

import httpx
import pytest
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    RateLimitError,
)

from app.modules.ai import errors
from app.modules.ai.providers.openai import OpenAIAdapter


def _status_error(status_code: int) -> APIStatusError:
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    response = httpx.Response(status_code, request=request)
    return APIStatusError("boom", response=response, body=None)


def test_timeout_maps_to_retryable_timeout_error() -> None:
    mapped = OpenAIAdapter._map_error(APITimeoutError(request=httpx.Request("POST", "https://x")))
    assert isinstance(mapped, errors.AITimeoutError)


def test_rate_limit_maps_to_retryable_rate_limit_error() -> None:
    rate_limit_exc = RateLimitError("rate limited", response=_status_error(429).response, body=None)
    mapped = OpenAIAdapter._map_error(rate_limit_exc)
    assert isinstance(mapped, errors.AIRateLimitError)


def test_auth_error_never_leaks_key_and_is_not_configured() -> None:
    auth_exc = AuthenticationError(
        "invalid api key: sk-secret123",
        response=_status_error(401).response,
        body=None,
    )
    mapped = OpenAIAdapter._map_error(auth_exc)
    assert isinstance(mapped, errors.AIProviderNotConfiguredError)
    assert "sk-secret123" not in str(mapped)
    assert "sk-secret123" not in mapped.as_dict().get("message", "")


def test_connection_error_is_retryable_provider_error() -> None:
    mapped = OpenAIAdapter._map_error(APIConnectionError(request=httpx.Request("POST", "https://x")))
    assert isinstance(mapped, errors.AIProviderError)


@pytest.mark.parametrize("status_code", [400, 404, 422])
def test_4xx_status_errors_are_non_retryable_validation_errors(status_code: int) -> None:
    mapped = OpenAIAdapter._map_error(_status_error(status_code))
    # Non-retryable: must NOT be one of the gateway's retry-eligible types.
    assert isinstance(mapped, errors.AIValidationError)
    non_retryable = (errors.AITimeoutError, errors.AIRateLimitError, errors.AIProviderError)
    assert not isinstance(mapped, non_retryable)


@pytest.mark.parametrize("status_code", [500, 502, 503])
def test_5xx_status_errors_remain_retryable_provider_errors(status_code: int) -> None:
    mapped = OpenAIAdapter._map_error(_status_error(status_code))
    assert isinstance(mapped, errors.AIProviderError)
