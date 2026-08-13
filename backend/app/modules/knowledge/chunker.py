"""Deterministic chunker (Phase 6 §11).

Splits cleaned text into ~`chunk_size` token chunks with ~`chunk_overlap`
overlap. Token estimation uses the same conservative ~4 characters/token rule
as `ContextBuilder`/`assembler` so budgets are consistent across the stack. The
splitting is purely deterministic (no ML, no random) so the same document
always yields the same chunk boundaries — positions are stable for idempotent
upserts (phase 6 §20).

Hard caps: `MAX_CHUNKS_PER_DOC` and `MAX_DOC_TOKENS`. A document past the
budget is rejected with a typed `ChunkBudgetError` (SEC-11 / TR-02) instead of
silently truncating or flooding the store.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.constants import (
    DEFAULT_CHUNK_OVERLAP_TOKENS,
    DEFAULT_CHUNK_SIZE_TOKENS,
    MAX_CHUNKS_PER_DOC,
    MAX_DOC_TOKENS,
)
from app.modules.knowledge.errors import ChunkBudgetError


def estimate_tokens(text: str) -> int:
    """Conservative token estimate: ~4 characters/token (matches context/assembler)."""
    return max(1, len(text) // 4)


def _split_into_token_windows(text: str, size: int, overlap: int) -> list[str]:
    """Greedy overlapping windows over rough tokens (no mid-word splits)."""
    words = text.split()
    windows: list[str] = []
    index = 0
    while index < len(words):
        window_words = words[index : index + size]
        windows.append(" ".join(window_words))
        if index + size >= len(words):
            break
        index += max(1, size - overlap)
    return windows


@dataclass(frozen=True)
class Chunk:
    """One retrievable unit with its provenance metadata."""

    position: int
    content: str
    token_count: int
    metadata: dict[str, Any]


def chunk_text(
    text: str,
    *,
    size: int = DEFAULT_CHUNK_SIZE_TOKENS,
    overlap: int = DEFAULT_CHUNK_OVERLAP_TOKENS,
    heading: str | None = None,
) -> list[Chunk]:
    """Chunk cleaned text; raise `ChunkBudgetError` beyond the document caps."""
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("chunk size/overlap invalid (overlap must be < size)")
    if estimate_tokens(text) > MAX_DOC_TOKENS:
        raise ChunkBudgetError(
            f"Document exceeds {MAX_DOC_TOKENS} tokens; split it into smaller files",
            code="ERR_TOO_MANY_CHUNKS",
        )

    windows = _split_into_token_windows(text, size=size, overlap=overlap)
    chunks: list[Chunk] = []
    for position, window in enumerate(windows, start=1):
        if position > MAX_CHUNKS_PER_DOC:
            raise ChunkBudgetError(
                f"Document produces more than {MAX_CHUNKS_PER_DOC} chunks; split it",
                code="ERR_TOO_MANY_CHUNKS",
            )
        meta: dict[str, Any] = {"position": position}
        if heading:
            meta["heading"] = heading
        chunks.append(
            Chunk(
                position=position,
                content=window,
                token_count=estimate_tokens(window),
                metadata=meta,
            )
        )
    return chunks


__all__ = ["Chunk", "chunk_text", "estimate_tokens"]
