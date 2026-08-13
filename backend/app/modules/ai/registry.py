"""Model registry — the backend-owned catalog of supported models (plan §4.10).

Models are code-level registrations (O-P4-MODEL-REGISTRY) with capabilities,
cost-per-1k-token rates (for estimation only; final numbers come from provider
usage when available), and context window. Unknown models are rejected at
config-write time so misconfiguration fails early, not at call time.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.modules.ai.errors import AIUnknownModelError

# Canonical operation names used by the gateway and usage_records.operation.
OP_GENERATE = "generate"
OP_EMBED = "embed"
OP_CLASSIFY = "classify"
OP_EXTRACT = "extract"
OP_PLAN = "plan"

OPERATIONS = (OP_GENERATE, OP_EMBED, OP_CLASSIFY, OP_EXTRACT, OP_PLAN)

# Supported providers (adapters live in app/modules/ai/providers).
PROVIDER_OPENAI = "openai"
PROVIDER_FAKE = "fake"
PROVIDERS = (PROVIDER_OPENAI, PROVIDER_FAKE)


@dataclass(frozen=True)
class ModelSpec:
    """Immutable catalog entry for one model."""

    key: str
    provider: str
    # Subset of OPERATIONS the model supports.
    capabilities: tuple[str, ...]
    context_window: int
    input_cost_per_1k: Decimal
    output_cost_per_1k: Decimal
    default_timeout_seconds: int


MODEL_REGISTRY: dict[str, ModelSpec] = {
    "gpt-4o-mini": ModelSpec(
        key="gpt-4o-mini",
        provider=PROVIDER_OPENAI,
        capabilities=(OP_GENERATE, OP_EMBED, OP_CLASSIFY, OP_EXTRACT),
        context_window=128_000,
        input_cost_per_1k=Decimal("0.00015"),
        output_cost_per_1k=Decimal("0.00060"),
        default_timeout_seconds=60,
    ),
    "gpt-4o": ModelSpec(
        key="gpt-4o",
        provider=PROVIDER_OPENAI,
        capabilities=(OP_GENERATE, OP_EMBED, OP_CLASSIFY, OP_EXTRACT),
        context_window=128_000,
        input_cost_per_1k=Decimal("0.00250"),
        output_cost_per_1k=Decimal("0.01000"),
        default_timeout_seconds=60,
    ),
    # Phase 6 embedding model (O-P6-MODEL): 1536 dims, cosine metric.
    "text-embedding-3-small": ModelSpec(
        key="text-embedding-3-small",
        provider=PROVIDER_OPENAI,
        capabilities=(OP_EMBED,),
        context_window=8_191,
        input_cost_per_1k=Decimal("0.00002"),
        output_cost_per_1k=Decimal("0.00002"),
        default_timeout_seconds=30,
    ),
    # Fake provider model for deterministic tests and local development
    # without a configured provider key (never used in production config).
    "fake-generator": ModelSpec(
        key="fake-generator",
        provider=PROVIDER_FAKE,
        capabilities=(OP_GENERATE, OP_EMBED, OP_CLASSIFY, OP_EXTRACT),
        context_window=4096,
        input_cost_per_1k=Decimal("0.00001"),
        output_cost_per_1k=Decimal("0.00001"),
        default_timeout_seconds=5,
    ),
    # Dedicated fake embedding model: deterministic SHA-256-seeded 1536-dim
    # vectors so Phase 6 retrieval tests run without a provider key. Kept
    # separate from `fake-generator` so the Phase 4 contract ("a generator
    # model does not embed") still holds.
    "fake-embedding": ModelSpec(
        key="fake-embedding",
        provider=PROVIDER_FAKE,
        capabilities=(OP_EMBED,),
        context_window=8_191,
        input_cost_per_1k=Decimal("0.00001"),
        output_cost_per_1k=Decimal("0.00001"),
        default_timeout_seconds=5,
    ),
}


def get_model(key: str) -> ModelSpec:
    """Return a ModelSpec or raise a typed not-found error."""
    model = MODEL_REGISTRY.get(key)
    if model is None:
        raise AIUnknownModelError(f"Unknown model: {key}")
    return model


def get_model_for_provider(provider: str, model_key: str) -> ModelSpec:
    """Return a ModelSpec ensuring the model belongs to the provider."""
    spec = get_model(model_key)
    if spec.provider != provider:
        raise AIUnknownModelError(
            f"Model '{model_key}' is not available for provider '{provider}'"
        )
    return spec


def estimate_cost_usd(
    spec: ModelSpec, *, input_tokens: int, output_tokens: int
) -> Decimal:
    """Estimate cost from registry rates (final numbers replace this later)."""
    return (
        (Decimal(input_tokens) * spec.input_cost_per_1k)
        + (Decimal(output_tokens) * spec.output_cost_per_1k)
    ) / Decimal("1000")


def public_model_list() -> list[dict]:
    """Safe, exportable view of the registry (no secrets; models only)."""
    return [
        {
            "key": spec.key,
            "provider": spec.provider,
            "capabilities": list(spec.capabilities),
            "context_window": spec.context_window,
        }
        for spec in MODEL_REGISTRY.values()
    ]


__all__ = [
    "MODEL_REGISTRY",
    "ModelSpec",
    "OPERATIONS",
    "OP_CLASSIFY",
    "OP_EMBED",
    "OP_EXTRACT",
    "OP_GENERATE",
    "OP_PLAN",
    "PROVIDERS",
    "PROVIDER_FAKE",
    "PROVIDER_OPENAI",
    "estimate_cost_usd",
    "get_model",
    "get_model_for_provider",
    "public_model_list",
]
