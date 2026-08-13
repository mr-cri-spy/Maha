"""PDF parser (Phase 6 §10) — pypdf text extraction with page markers.

Extracts per-page text and concatenates with `[Page N]` separators so the
chunker can attach page-level provenance to each chunk. A corrupt/encrypted PDF
raises a typed ParseError instead of crashing the worker.
"""

from __future__ import annotations

from io import BytesIO

from app.modules.knowledge.errors import ParseError
from app.modules.knowledge.parsers import ParsedDocument


def parse_pdf(data: bytes) -> ParsedDocument:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ParseError(
            "PDF support is not installed", code="ERR_PARSE_PDF_LIBRARY"
        ) from None

    try:
        reader = PdfReader(BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - pypdf raises varied exceptions
        raise ParseError(
            "Could not open PDF file", code="ERR_PARSE_PDF_OPEN"
        ) from exc

    if reader.is_encrypted:
        raise ParseError("Encrypted PDFs are not supported", code="ERR_PARSE_PDF_ENCRYPTED")

    pages: list[str] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:  # noqa: BLE001 - a single bad page
            text = ""
            raise ParseError(
                f"Could not read page {index}; malformed PDF",
                code="ERR_PARSE_PDF_PAGE",
            ) from exc
        if text.strip():
            pages.append(f"[Page {index}]\n{text.strip()}")
    return ParsedDocument(text="\n\n".join(pages), title=None)


__all__ = ["parse_pdf"]
