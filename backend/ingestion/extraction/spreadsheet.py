"""Spreadsheet extraction (one block per sheet).

`.xlsx` is read with openpyxl (`data_only=True`, so a budget cell yields the
cached number rather than `=SUM(...)`) and then shaped with pandas. `.xls`
(BIFF) is read with xlrd 1.2 directly: current pandas refuses that release,
and xlrd 2.x cannot open BIFF files at all. Each data row becomes one
self-contained line of `Header: value` pairs, so a chunk still names the
column when the header row itself is not in that chunk.

Empty sheets and unreadable workbooks are reported as warnings. They do not
raise: one corrupt attachment must not abort the rest of the ingestion run.
"""

from __future__ import annotations

import io
import logging

import pandas as pd
from openpyxl import load_workbook

from ingestion.extraction.models import ExtractedDocument, TextBlock

logger = logging.getLogger(__name__)

MAX_ROWS_PER_SHEET = 2000
_OLE_MAGIC = b"\xd0\xcf\x11\xe0"


def extract(content: bytes) -> ExtractedDocument:
    """Extract one text block per non-empty sheet, including hidden ones."""
    if not content:
        return ExtractedDocument(
            blocks=(), backend="pandas", warnings=("empty spreadsheet",)
        )

    try:
        frames, backend, warnings = _read_sheets(content)
    except Exception as exc:  # noqa: BLE001 - xlrd and openpyxl raise their own types
        # Corrupt OLE/zip workbooks must be recorded and skipped, not abort
        # the rest of the ingestion batch.
        logger.warning("Unreadable spreadsheet: %s", exc)
        return ExtractedDocument(
            blocks=(),
            backend="pandas",
            warnings=(f"unreadable spreadsheet: {exc}",),
        )

    blocks: list[TextBlock] = []
    for title, frame in frames.items():
        text, truncated = _sheet_text(frame, title)
        if truncated:
            warnings.append(f"sheet {title!r}: truncated at {MAX_ROWS_PER_SHEET} rows")
        if not text:
            warnings.append(f"sheet {title!r}: no extractable text")
            continue
        blocks.append(
            TextBlock(
                order=len(blocks),
                text=text,
                locator={"sheet": title, "rows": text.count("\n") + 1},
                heading=title,
            )
        )

    return ExtractedDocument(
        blocks=tuple(blocks), backend=backend, warnings=tuple(warnings)
    )


def _read_sheets(
    content: bytes,
) -> tuple[dict[str, pd.DataFrame], str, list[str]]:
    if content.startswith(_OLE_MAGIC):
        frames, warnings = _read_xls(content)
        return frames, "pandas+xlrd", warnings

    warnings: list[str] = []
    frames: dict[str, pd.DataFrame] = {}
    workbook = load_workbook(
        io.BytesIO(content), read_only=True, data_only=True, keep_links=False
    )
    try:
        # sheetnames, not workbook.active: every tab is a separate section.
        for name in workbook.sheetnames:
            sheet = workbook[name]
            if not hasattr(sheet, "iter_rows"):
                warnings.append(f"sheet {name!r}: not a worksheet")
                continue
            rows: list[list[object]] = []
            for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if row_index > MAX_ROWS_PER_SHEET:
                    warnings.append(
                        f"sheet {name!r}: truncated at {MAX_ROWS_PER_SHEET} rows"
                    )
                    break
                rows.append(list(row))
            frames[name] = pd.DataFrame(rows)
    finally:
        workbook.close()
    return frames, "pandas+openpyxl", warnings


def _read_xls(content: bytes) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """Read a BIFF workbook with xlrd and hand the rows to pandas."""
    import xlrd

    book = xlrd.open_workbook(file_contents=content)
    frames: dict[str, pd.DataFrame] = {}
    warnings: list[str] = []
    # sheet_names(), not sheet_by_index(0): a budget workbook is many tabs.
    for name in book.sheet_names():
        sheet = book.sheet_by_name(name)
        if sheet.nrows > MAX_ROWS_PER_SHEET:
            warnings.append(f"sheet {name!r}: truncated at {MAX_ROWS_PER_SHEET} rows")
        limit = min(sheet.nrows, MAX_ROWS_PER_SHEET)
        rows = [
            [sheet.cell_value(row, column) for column in range(sheet.ncols)]
            for row in range(limit)
        ]
        frames[name] = pd.DataFrame(rows)
    return frames, warnings


def _sheet_text(frame: pd.DataFrame, title: str) -> tuple[str, bool]:
    """Render a sheet as one labelled line per data row.

    The tab name is on every line. A later chunk split must still be able to
    say which sheet a row came from, not only which file.
    """
    if frame.empty:
        return "", False

    cleaned = frame.dropna(how="all").dropna(axis=1, how="all")
    if cleaned.empty:
        return "", False

    truncated = len(cleaned.index) > MAX_ROWS_PER_SHEET
    cleaned = cleaned.iloc[:MAX_ROWS_PER_SHEET]

    first = cleaned.iloc[0]
    body = cleaned.iloc[1:]
    if _is_header(first) and not body.empty:
        headers = [_label(value, index) for index, value in enumerate(first.tolist())]
    else:
        headers = [f"Columna {index + 1}" for index in range(cleaned.shape[1])]
        body = cleaned

    lines: list[str] = []
    for _, row in body.iterrows():
        pairs = [
            f"{header}: {_cell(value)}"
            for header, value in zip(headers, row.tolist(), strict=True)
            if not _blank(value)
        ]
        if pairs:
            lines.append(f"[Pestanya: {title}] " + " | ".join(pairs))
    return "\n".join(lines), truncated


def _is_header(row: pd.Series) -> bool:
    """True when the row looks like labels rather than a data record."""
    values = [value for value in row.tolist() if not _blank(value)]
    if not values:
        return False
    return all(
        isinstance(value, str) and not value.strip().isdigit() for value in values
    )


def _label(value: object, index: int) -> str:
    if _blank(value):
        return f"Columna {index + 1}"
    return _cell(value)


def _cell(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and pd.isna(value):
        return True
    return isinstance(value, str) and not value.strip()
