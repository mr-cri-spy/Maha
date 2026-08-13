"""Plain-text parser (Phase 6 §10) — TXT and Markdown.

`parse_text` decodes bytes as UTF-8 (falling back to latin-1 for legacy files)
and strips BOM/line-noise. `parse_markdown` additionally lifts `#`-level
headings as structure hints the chunker attaches to chunks.
"""

from __future__ import annotations

import re

from app.modules.knowledge.parsers import ParsedDocument

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")
_BOM = b"\xef\xbb\xbf"


def _decode(data: bytes) -> str:
    if data.startswith(_BOM):
        data = data[len(_BOM) :]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


def parse_text(data: bytes) -> ParsedDocument:
    return ParsedDocument(text=_decode(data).strip(), title=None)


def parse_markdown(data: bytes) -> ParsedDocument:
    raw = _decode(data)
    lines = raw.splitlines()
    headings: list[str] = []
    cleaned: list[str] = []
    for line in lines:
        match = _HEADING_RE.match(line.strip())
        if match:
            headings.append(match.group(2).strip())
            cleaned.append(match.group(2).strip())
        else:
            cleaned.append(line)
    return ParsedDocument(text="\n".join(cleaned).strip(), title=None, headings=headings or None)


__all__ = ["parse_markdown", "parse_text"]
