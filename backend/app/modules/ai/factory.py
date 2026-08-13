"""Gateway factory — builds the provider adapter set from backend settings.

Provider API keys come from `config.settings` (environment/secret manager);
never from the model, the database, or the frontend (AI-07, O-P4-PROVIDERS).
Only providers with a configured key are wired, so calling one that isn't
configured fails fast with AIProviderNotConfiguredError.
"""

from __future__ import annotations

from app.modules.ai.gateway import AIGateway
from app.modules.ai.providers import ProviderAdapter
from app.modules.ai.providers.fake import FakeAdapter
from app.modules.ai.providers.openai import OpenAIAdapter
from config.logging import get_logger
from config.settings import get_settings

logger = get_logger(__name__)


def build_adapters(*, force_openai: bool = False) -> dict[str, ProviderAdapter]:
    """Collect the enabled provider adapters.

    The fake adapter is wired only outside production: it exists purely for
    local/dev/test wiring checks and must never be a selectable provider on a
    live deployment (AI-07 config-vs-execution boundary).
    """
    settings = get_settings()
    adapters: dict[str, ProviderAdapter] = {}
    if not settings.is_production:
        adapters["fake"] = FakeAdapter()

    if settings.openai_api_key or force_openai:
        adapters["openai"] = OpenAIAdapter(api_key=settings.openai_api_key)
    elif not force_openai:
        logger.info("ai.providers.openai_not_configured", extra={"reason": "missing api key"})

    return adapters


def build_gateway() -> AIGateway:
    """Return the application-wide gateway (adapters derived from settings)."""
    return AIGateway(adapters=build_adapters())


__all__ = ["build_adapters", "build_gateway"]
