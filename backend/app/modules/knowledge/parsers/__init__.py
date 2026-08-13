"""Document parsers (Phase 6 §10).

Each parser extracts plain text + lightweight structure (pages/headings) from a
supported binary/text format. Parsers are pure: they never touch the DB, the
storage layer, or the network. A malformed/corrupt file raises a controlled
`ParseError` (never an unhandled exception) so ingestion records a typed FAILED
state instead of crashing the worker.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.modules.knowledge.errors import EmptyContentError, ParseError


@dataclass(frozen=True)
class ParsedDocument:
    """Normalized parser output: plain text + light structure metadata."""

    text: str
    title: str | None = None
    # Optional heading hint per extracted text block (Markdown/HTML use it).
    headings: list[str] | None = None

    def require_content(self) -> None:
        """Raise EmptyContentError when a document yields no retrievable text."""
        if not (self.text or "").strip():
            raise EmptyContentError(
                "Document contains no extractable text", code=code_for("EMPTY")
            )


def code_for(suffix: str) -> str:
    """Helpers: stable parser error code for a detection/parse failure."""
    return f"ERR_PARSE_{suffix}"


def _extension_document_type(filename: str) -> str | None:
    name = (filename or "").lower()
    mapping = {
        ".pdf": "PDF",
        ".docx": "DOCX",
        ".xlsx": "XLSX",
        ".txt": "TXT",
        ".md": "MD",
        ".markdown": "MD",
        ".html": "HTML",
        ".htm": "HTML",
    }
    for suffix, doc_type in mapping.items():
        if name.endswith(suffix):
            return doc_type
    return None


def detect_document_type(filename: str, data: bytes | None = None) -> str | None:
    """Strongest available format detection for an upload.

    Magic-byte sniffing wins when it disagrees with the extension (a `.pdf`
    that is really an HTML file is never parsed as PDF — SEC-11), otherwise the
    extension maps the format. Binary detection is binary-safe; text files
    (TXT/MD) fall through to the extension because they have no magic prefix.
    """
    extension_type = _extension_document_type(filename)
    if data:
        magic_type = magic_document_type(data)
        if magic_type is not None:
            return magic_type
    return extension_type


def magic_document_type(data: bytes) -> str | None:
    """Content-sniff the real format (never trust the client filename alone)."""
    if not data:
        return None
    if data[:5] == b"%PDF-":
        return "PDF"
    if data[:2] == b"PK":
        # .docx/.xlsx are ZIP containers; distinguish by inner member names.
        if b"word/document.xml" in data:
            return "DOCX"
        if b"xl/workbook.xml" in data:
            return "XLSX"
        return None
    head = data[:512].lstrip().lower()
    if head.startswith(b"<html") or b"<html>" in head or b"<html " in head:
        return "HTML"
    if head.startswith(b"<!doctype html") or b"<!doctype html" in head:
        return "HTML"
    return None


ALLOWED_PARSERS: set[str] = {"PDF", "DOCX", "XLSX", "TXT", "MD", "HTML"}


def parse_document(data: bytes, doc_type: str) -> ParsedDocument:
    """Route bytes through the registered parser for `doc_type`.

    Raises `ParseError` (with a stable code) for unsupported types or corrupt
    files so ingestion can record a typed FAILED state instead of crashing.
    """
    if doc_type == "PDF":
        from app.modules.knowledge.parsers.pdf import parse_pdf

        return parse_pdf(data)
    if doc_type == "DOCX":
        from app.modules.knowledge.parsers.docx import parse_docx

        return parse_docx(data)
    if doc_type == "XLSX":
        from app.modules.knowledge.parsers.xlsx import parse_xlsx

        return parse_xlsx(data)
    if doc_type in ("TXT", "MD"):
        from app.modules.knowledge.parsers.text import parse_markdown, parse_text

        return parse_markdown(data) if doc_type == "MD" else parse_text(data)
    if doc_type == "HTML":
        from app.modules.knowledge.parsers.html import parse_html

        return parse_html(data)
    raise ParseError(f"Unsupported document type: {doc_type}", code="ERR_PARSE_UNSUPPORTED")


__all__ = [
    "ALLOWED_PARSERS",
    "EmptyContentError",
    "ParseError",
    "ParsedDocument",
    "code_for",
    "detect_document_type",
    "magic_document_type",
    "parse_document",
]
