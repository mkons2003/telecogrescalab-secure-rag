"""XLSX extraction (one block per sheet).

Read with `data_only=True` so formula cells yield their cached computed value
instead of the formula text: a budget row should ingest as "1250" rather than
"=SUM(B2:B9)".
"""

from __future__ import annotations

import io

from openpyxl import load_workbook

from ingestion.extraction.models import ExtractedDocument, TextBlock

MAX_ROWS_PER_SHEET = 2000


def extract(content: bytes) -> ExtractedDocument:
    workbook = load_workbook(
        io.BytesIO(content), read_only=True, data_only=True, keep_links=False
    )
    blocks: list[TextBlock] = []
    warnings: list[str] = []

    try:
        for sheet in workbook.worksheets:
            lines: list[str] = []
            for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if row_index > MAX_ROWS_PER_SHEET:
                    warnings.append(
                        f"sheet {sheet.title!r}: truncated at "
                        f"{MAX_ROWS_PER_SHEET} rows"
                    )
                    break
                cells = [
                    str(value).strip() for value in row if value not in (None, "")
                ]
                if cells:
                    lines.append(" | ".join(cells))

            if not lines:
                continue

            blocks.append(
                TextBlock(
                    order=len(blocks),
                    text="\n".join(lines),
                    locator={"sheet": sheet.title, "rows": len(lines)},
                    heading=sheet.title,
                )
            )
    finally:
        workbook.close()

    return ExtractedDocument(
        blocks=tuple(blocks), backend="openpyxl", warnings=tuple(warnings)
    )
