"""Phase 6 unit tests: parsing, cleaning, chunking, state machine, storage.

Pure-Python units with no DB/AI dependency — they pin the deterministic
pipeline behaviour (magic sniffing, token windows, transition rules) that the
ingestion/crawl/embed paths rely on.
"""

from __future__ import annotations

import pytest

from app.modules.knowledge.chunker import Chunk, ChunkBudgetError, chunk_text, estimate_tokens
from app.modules.knowledge.clean import clean_text
from app.modules.knowledge.errors import EmptyContentError
from app.modules.knowledge.parsers import detect_document_type, magic_document_type, parse_document
from app.modules.knowledge.state import (
    transition_document,
    transition_source,
)


# --- parsing + sniffing ------------------------------------------------------
def test_magic_detection_pdf() -> None:
    assert magic_document_type(b"%PDF-1.7 rest") == "PDF"


def test_magic_detection_docx() -> None:
    # DOCX/XLSX are ZIP containers; DOCX is distinguished by its inner member.
    assert magic_document_type(b"PK\x03\x04rest word/document.xml") == "DOCX"


def test_magic_detection_html() -> None:
    assert magic_document_type(b"<!DOCTYPE html><html>") == "HTML"


def test_magic_detection_unknown_is_none() -> None:
    assert magic_document_type(b"just some text that is plain") is None


def test_detect_prefers_magic_over_extension() -> None:
    # A file named .txt whose magic is actually HTML (sniff wins, §9/SEC-04).
    assert detect_document_type("notes.txt", b"<!DOCTYPE html>rocks") == "HTML"


def test_parse_text() -> None:
    parsed = parse_document(b"Hello   world\n\n\nSecond paragraph", "TXT")
    assert "hello" in parsed.text.lower() or "Hello" in parsed.text


def test_parse_requires_content_raises() -> None:
    with pytest.raises(EmptyContentError):
        parse_document(b"\n\n\n   ", "TXT").require_content()


def test_parse_unknown_type_raises() -> None:
    from app.modules.knowledge.errors import ParseError

    with pytest.raises(ParseError):
        parse_document(b"anything", "BOGUS")


# --- cleaning ----------------------------------------------------------------
def test_clean_normalizes_whitespace() -> None:
    # Blank runs collapse to two newlines, \r\n becomes \n.
    assert clean_text("a\r\nb\n\n\nc") == "a\nb\n\nc"


# --- chunking ----------------------------------------------------------------
def test_chunk_single_small_text() -> None:
    chunks = chunk_text("A" * 100, heading="doc")
    assert len(chunks) == 1
    assert isinstance(chunks[0], Chunk)
    assert chunks[0].position == 1
    assert chunks[0].metadata == {"position": 1, "heading": "doc"}


def test_chunk_reuses_positions_across_window() -> None:
    text = " ".join(f"word{i}" for i in range(500))
    chunks = chunk_text(text, size=100, overlap=20)
    assert len(chunks) > 1
    positions = [c.position for c in chunks]
    assert positions == list(range(1, len(chunks) + 1))


def test_estimate_tokens_consistent() -> None:
    assert estimate_tokens("hello world") == 2
    assert estimate_tokens("") == 1


def test_chunk_budget_raises_when_huge() -> None:
    with pytest.raises(ChunkBudgetError):
        chunk_text("word " * 400_000, size=800)


# --- state machine -----------------------------------------------------------
def test_source_activate_and_disable() -> None:
    assert transition_source("DRAFT", "activate") == "ACTIVE"
    assert transition_source("ACTIVE", "disable") == "DISABLED"
    assert transition_source("DISABLED", "activate") == "ACTIVE"


def test_source_archive_is_terminal() -> None:
    assert transition_source("ACTIVE", "archive") == "ARCHIVED"


def test_source_invalid_transition_raises() -> None:
    from app.modules.knowledge.errors import SourceStateError

    with pytest.raises(SourceStateError):
        transition_source("ARCHIVED", "activate")


def test_document_claims_and_ready() -> None:
    assert transition_document("PENDING", "claim") == "PROCESSING"
    assert transition_document("PROCESSING", "ready") == "READY"


def test_document_reindex_cycle() -> None:
    assert transition_document("READY", "reindex_claim") == "REINDEXING"
    assert transition_document("REINDEXING", "ready") == "READY"


def test_document_reset_and_fail_stale() -> None:
    assert transition_document("PROCESSING", "reset") == "PENDING"
    assert transition_document("PROCESSING", "fail_stale") == "FAILED"
    # A reindex interrupted mid-write falls back to READY (previous state valid).
    assert transition_document("REINDEXING", "fail_stale") == "READY"


def test_document_illegal_transition_raises() -> None:
    from app.modules.knowledge.errors import IngestStateError

    with pytest.raises(IngestStateError):
        transition_document("READY", "claim")


# --- storage -----------------------------------------------------------------
def test_local_storage_roundtrip(tmp_path, monkeypatch) -> None:
    from app.modules.knowledge.storage import get_storage_service

    monkeypatch.setenv("KNOWLEDGE_STORAGE_ROOT", str(tmp_path))
    from config.settings import get_settings

    get_settings.cache_clear()
    storage = get_storage_service()
    slot = storage.store(organization_id=7, document_id=42, filename="a.txt", data=b"hello")
    assert slot.startswith("local://")
    assert storage.retrieve(slot) == b"hello"
    storage.delete(slot)
    assert storage.retrieve(slot) is None
    get_settings.cache_clear()


def test_local_storage_sanitizes_traversal(tmp_path, monkeypatch) -> None:
    from app.modules.knowledge.storage import get_storage_service

    monkeypatch.setenv("KNOWLEDGE_STORAGE_ROOT", str(tmp_path))
    from config.settings import get_settings

    get_settings.cache_clear()
    storage = get_storage_service()
    # `../evil.txt` is sanitized to its basename — never a path escape.
    slot = storage.store(organization_id=7, document_id=42, filename="../evil.txt", data=b"x")
    assert "/evil.txt" in slot
    assert storage.retrieve(slot) == b"x"
    get_settings.cache_clear()


def test_local_storage_rejects_escape_slot(tmp_path, monkeypatch) -> None:
    from app.modules.knowledge.storage import get_storage_service

    monkeypatch.setenv("KNOWLEDGE_STORAGE_ROOT", str(tmp_path))
    from config.settings import get_settings

    get_settings.cache_clear()
    storage = get_storage_service()
    with pytest.raises(ValueError):
        storage.retrieve("local://7/42/../../etc/passwd")
    get_settings.cache_clear()


# --- crawler SSRF boundary (§9.1 / P6-R1 review) -----------------------------
def test_assert_safe_url_rejects_private_targets() -> None:
    from app.modules.knowledge.crawl import _assert_safe_url
    from app.modules.knowledge.errors import CrawlError

    for bad in (
        "http://127.0.0.1/admin",
        "http://localhost:8000/internal",
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://[::1]/",
        "http://172.16.5.5/",
        "http://internal-hostname.local/docs",
        "ftp://example.com/file",  # non-http scheme
    ):
        with pytest.raises(CrawlError):
            _assert_safe_url(bad)


def test_assert_safe_url_accepts_public_hostname() -> None:
    from app.modules.knowledge.crawl import _assert_safe_url

    # A public hostname passes the static (DNS-free) boundary check.
    assert _assert_safe_url("https://example.com/docs/page") is None
    assert _assert_safe_url("http://www.public.example.org/") is None
