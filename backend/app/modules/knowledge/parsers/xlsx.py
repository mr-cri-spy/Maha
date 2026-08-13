"""XLSX parser (Phase 6 §10) — openpyxl cell-table serialization.

Each worksheet becomes a `[Sheet: <name>]` block; rows are joined per sheet so
retrieval keeps tabular context. Only the default (data_only) cell values are
exported — formulas evaluate to their cached values or None, never code.
"""

from __future__ import annotations

from app.modules.knowledge.errors import ParseError
from app.modules.knowledge.parsers import ParsedDocument


def parse_xlsx(data: bytes) -> ParsedDocument:
    try:
        import openpyxl
    except ImportError:
        raise ParseError(
            "XLSX support is not installed", code="ERR_PARSE_XLSX_LIBRARY"
        ) from None

    try:
        import io

        workbook = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        blocks: list[str] = []
        for sheet in workbook.worksheets:
            rows: list[str] = []
            for row in sheet.iter_rows(values_only=True):
                cells = [str(cell).strip() for cell in row if cell is not None]
                line = " | ".join(c for c in cells if c)
                if line:
                    rows.append(line)
            if rows:
                blocks.append(f"[Sheet: {sheet.title}]\n" + "\n".join(rows))
    except Exception as exc:  # noqa: BLE001 - corrupt workbook / bad package
        raise ParseError(
            "Could not read XLSX file (corrupt or not a valid spreadsheet)",
            code="ERR_PARSE_XLSX_OPEN",
        ) from exc

    return ParsedDocument(text="\n\n".join(blocks), title=None)


__all__ = ["parse_xlsx"]
