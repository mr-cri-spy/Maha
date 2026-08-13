"""DOCX parser (Phase 6 §10) — python-docx paragraph extraction.

Keeps paragraph order and section heading text so the chunker can carry a
heading hint. Corrupt `.docx` files (broken ZIP / not actually a docx) raise a
typed ParseError.
"""

from __future__ import annotations

from app.modules.knowledge.errors import ParseError
from app.modules.knowledge.parsers import ParsedDocument


def parse_docx(data: bytes) -> ParsedDocument:
    try:
        import docx  # python-docx
    except ImportError:
        raise ParseError(
            "DOCX support is not installed", code="ERR_PARSE_DOCX_LIBRARY"
        ) from None

    try:
        import io

        document = docx.Document(io.BytesIO(data))
        paragraphs = [p.text for p in document.paragraphs if (p.text or "").strip()]
        text = "\n\n".join(paragraphs)
    except Exception as exc:  # noqa: BLE001 - corrupt ZIP / bad package
        raise ParseError(
            "Could not read DOCX file (corrupt or not a valid document)",
            code="ERR_PARSE_DOCX_OPEN",
        ) from exc

    headings: list[str] = []
    for paragraph in document.paragraphs:
        if paragraph.style and paragraph.style.name.lower().startswith("heading"):
            heading_text = (paragraph.text or "").strip()
            if heading_text:
                headings.append(heading_text)

    return ParsedDocument(text=text, title=None, headings=headings or None)


__all__ = ["parse_docx"]
