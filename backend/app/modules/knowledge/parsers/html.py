"""HTML parser (Phase 6 §10) — BeautifulSoup main-content extraction.

Uses the new `lxml` html tree builder for speed and strips script/style/nav
boilerplate so junk does not pollute chunks. Untrusted markup is treated as
DATA only (never rendered/executed); extraction keeps text in reading order.
"""

from __future__ import annotations

from app.modules.knowledge.errors import ParseError
from app.modules.knowledge.parsers import ParsedDocument

_REMOVABLE = ("script", "style", "nav", "header", "footer", "noscript", "form")


def parse_html(data: bytes) -> ParsedDocument:
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        raise ParseError(
            "HTML support is not installed", code="ERR_PARSE_HTML_LIBRARY"
        ) from None

    try:
        soup = BeautifulSoup(data, "lxml")
        for tag in soup(_REMOVABLE):
            tag.decompose()
        title = soup.title.get_text(" ", strip=True) if soup.title else None
        for node in soup.find_all(["h1", "h2", "h3", "h4"]):
            node.append("\n\n")
        text = soup.get_text("\n", strip=True)
    except Exception as exc:  # noqa: BLE001 - bad markup / lxml hiccup
        raise ParseError(
            "Could not parse HTML content", code="ERR_PARSE_HTML_OPEN"
        ) from exc

    return ParsedDocument(text=text.strip(), title=title or None)


__all__ = ["parse_html"]
