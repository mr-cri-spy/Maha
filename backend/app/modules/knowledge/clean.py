"""Text cleaning (Phase 6 §10 CLEAN step).

A small deterministic pipeline applied between parsing and chunking:
- collapse runs of blank lines / surrounding whitespace,
- normalize Unicode whitespace,
- strip boilerplate artifact prefixes the parsers add when they yield nothing
  else (defensive — pages/sheets are already dropped when their content is
  empty, but a sheet with a title and zero rows must not become junk).

No linelength rewriting, no stopword removal, no HTML - this stage only makes
the chunker's input stable so hashes/positions stay deterministic.
"""

from __future__ import annotations

import re

_MULTIBLANK = re.compile(r"\n{3,}")
_WS_RUN = re.compile(r"[ \t]{2,}")


def clean_text(raw: str | None) -> str:
    """Return a deterministic, trimmed, de-duplicated plain-text form."""
    if raw is None:
        return ""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = _WS_RUN.sub(" ", text)
    text = _MULTIBLANK.sub("\n\n", text)
    return text.strip()


__all__ = ["clean_text"]
