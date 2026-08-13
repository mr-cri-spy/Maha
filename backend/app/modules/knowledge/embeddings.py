"""EmbeddingService (Phase 6 §12) — the full, metered embed operation.

Sits on the EXISTING Phase 4 gateway — there is no new provider architecture.
For each batch of texts it runs, in order:

1. Limits admission against the ORGANIZATION daily ceiling (`LimitsEngine.preflight`
   with employee_id=None, since knowledge embedding is org-level, not employee-bound;
   D-ORG-BUDGET). Uses the embedding model spec for the cost projection.
2. `AIGateway.embed()` (registry capability check + bounded retry on transients).
3. Per-batch `UsageRecorder.record(..., operation='embed')` ALWAYS — including on
   provider failure — so no provider call is ever unbilled (SEC-11 / §23).
4. Audit `ai.embed` on failure/denial (existing `ai.retry`/`ai.*` vocabulary;
   worker actor tags come from the calling service).

Model/dimension lock: the caller persists `model` + `dimensions` on the
document so retrieval can refuse a silent mix (ERR_EMBEDDING_MODEL_MISMATCH).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.ai import errors
from app.modules.ai.employee_config import AIEmployeeConfig
from app.modules.ai.factory import build_gateway
from app.modules.ai.gateway import AIGateway
from app.modules.ai.limits import LimitsEngine
from app.modules.ai.providers.base import ProviderUsage
from app.modules.ai.registry import estimate_cost_usd, get_model_for_provider
from app.modules.ai.usage import UsageRecorder
from app.modules.audit import events
from app.modules.audit.service import record_audit
from config.logging import get_logger
from config.settings import get_settings

logger = get_logger(__name__)

# Max tokens per single embedding text (text-embedding-3-small input ceiling).
EMBED_MAX_INPUT_TOKENS = 8_191


@dataclass
class EmbeddingResult:
    """One metered embedding run: vectors aligned to input order."""

    vectors: list[list[float]]
    model: str
    dimensions: int
    total_tokens: int
    estimated_cost_usd: Decimal


class EmbeddingService:
    """Orchestrates limits + gateway + metering for knowledge embeddings."""

    def __init__(
        self,
        db: Session,
        *,
        gateway: AIGateway | None = None,
        limits: LimitsEngine | None = None,
        usage: UsageRecorder | None = None,
    ) -> None:
        self._db = db
        settings = get_settings()
        self._provider = settings.ai_default_provider
        self._model = settings.ai_embed_model
        self._dimensions = settings.ai_embed_dimensions
        self._batch_size = settings.ai_embed_batch_size
        self._timeout_seconds = get_model_for_provider(
            self._provider, self._model
        ).default_timeout_seconds
        self._gateway = gateway or build_gateway()
        self._limits = limits or LimitsEngine(db)
        self._usage = usage or UsageRecorder(db)

    def embed(
        self,
        *,
        organization_id: int,
        texts: list[str],
        user_id: int | None = None,
    ) -> EmbeddingResult:
        """Embed `texts`, metered as one `ai.embed` usage record set.

        Admission is org-level (employee_id=None): knowledge ingestion is not
        bound to a single employee's config (O-P6 contexts are org-wide). The
        spec is used only to validate the model exists + project cost.
        """
        spec = get_model_for_provider(self._provider, self._model)
        if not texts:
            raise errors.AIValidationError("Nothing to embed", code="AI_EMBED_EMPTY")

        estimated_tokens = sum(len(text) // 4 for text in texts)
        estimated_cost = estimate_cost_usd(
            spec, input_tokens=estimated_tokens, output_tokens=0
        )
        # Admission config carries only the token/run ceilings the engine reads.
        config = AIEmployeeConfig(
            provider=self._provider,
            model=self._model,
            max_tokens_per_run=EMBED_MAX_INPUT_TOKENS,
        )
        try:
            self._limits.preflight(
                config,
                organization_id=organization_id,
                employee_id=None,
                estimated_cost_usd=estimated_cost,
            )
        except errors.AIBudgetExceededError as exc:
            record_audit(
                self._db,
                action=events.AI_BUDGET_STOPPED,
                resource_type="knowledge_embedding",
                organization_id=organization_id,
                user_id=user_id,
                outcome="denied",
                details={
                    "error_code": exc.code,
                    "estimated_cost_usd": str(estimated_cost),
                    "model": self._model,
                },
            )
            raise
        self._db.commit()

        vectors: list[list[float]] = []
        total_tokens = 0
        total_cost = Decimal("0")
        try:
            for offset in range(0, len(texts), self._batch_size):
                batch = texts[offset : offset + self._batch_size]
                batch_tokens = sum(len(text) // 4 for text in batch)
                # Meter the ACTUAL batch cost, never the whole-call estimate:
                # recording the full-document cost once per batch would inflate
                # usage/budget by the batch count (SEC-11 metering accuracy).
                batch_cost = estimate_cost_usd(
                    spec, input_tokens=batch_tokens, output_tokens=0
                )
                request_id = uuid.uuid4().hex[:24]
                error: errors.AIError | None = None
                try:
                    batch_vectors = self._gateway.embed(
                        provider=self._provider,
                        model=self._model,
                        texts=batch,
                        timeout_seconds=self._timeout_seconds,
                        max_retries=2,
                    )
                    vectors.extend(batch_vectors)
                except errors.AIError as exc:
                    error = exc
                    logger.warning(
                        "knowledge.embed.batch_failed",
                        extra={
                            "organization_id": organization_id,
                            "batch_offset": offset,
                            "error_code": exc.code,
                        },
                    )
                status = "ok" if error is None else "failed"
                usage = ProviderUsage(
                    input_tokens=batch_tokens,
                    output_tokens=0,
                    total_tokens=batch_tokens,
                    latency_ms=0,
                )
                self._usage.record(
                    organization_id=organization_id,
                    employee_id=None,
                    user_id=user_id,
                    provider=self._provider,
                    model=self._model,
                    operation="embed",
                    usage=usage,
                    status=status,
                    error_code=error.code if error else None,
                    request_id=request_id,
                    estimated_cost_usd=batch_cost if error is None else Decimal("0"),
                    data_sent_summary={"what": "business_knowledge", "texts": len(batch)},
                )
                total_tokens += batch_tokens
                if status == "ok":
                    total_cost += batch_cost
                if error is not None:
                    raise error
        finally:
            # Release the single pre-flight reservation now that all batches
            # are metered (the ledger reflects committed spend only; runtime §4).
            self._limits.settle(
                organization_id=organization_id,
                employee_id=None,
                amount=estimated_cost,
            )
            self._db.commit()

        return EmbeddingResult(
            vectors=vectors,
            model=self._model,
            dimensions=self._dimensions,
            total_tokens=total_tokens,
            estimated_cost_usd=total_cost,
        )


__all__ = ["EmbeddingService", "EmbeddingResult"]
