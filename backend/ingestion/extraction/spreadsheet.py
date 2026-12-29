"""Generic spreadsheet extraction driven by grid topology.

The parser does not know sheet names, filenames, or the subject of the
workbook. It only looks at the shape of the grid:

1. Read every sheet (``.xlsx`` with openpyxl, ``.xls`` with xlrd).
2. Propagate merged cells horizontally and vertically, and remember the span
   so a value that covers several rows can be treated as a parent.
3. Drop columns that are empty everywhere. Blank rows stay in place: they
   separate stacked blocks.
4. Split each sheet into blocks. A block is a header band plus the data rows
   under it. A full-width title, a blank row, or a new header row starts
   another block. Header rows that sit above a blank line are kept and
   applied to the next block, so a banner is not cut off from its table.
5. Classify each block from its columns:
   - **matrix** — one or more row-key columns, and a value grid that is
     mostly numeric or a small repeated vocabulary (calendars, quantity
     grids). One fact per occupied intersection.
   - **column list** — several side-by-side lists whose headers are longer
     than the items under them. One fact per column.
   - **records** — a header row and one entity per data row. A vertical
     merge on the left is a parent and is copied into the section context.
6. Emit one self-contained fact per datum, plus a sheet summary. Each fact
   is a metadata line and a prose line:

   ``[FILE: … | SHEET: … | SECTION_CONTEXT: … | SPATIAL_HEADERS: {…}]``
   ``<sentence that restates the cell against its row and column context>``

Empty sheets and unreadable workbooks become warnings. They do not raise:
one corrupt attachment must not abort the rest of the ingestion run.
"""

from __future__ import annotations

import io
import itertools
import logging
import math
from dataclasses import dataclass, field
from datetime import date, datetime

from openpyxl import load_workbook

from ingestion.extraction.models import ExtractedDocument, TextBlock

logger = logging.getLogger(__name__)

MAX_ROWS_PER_SHEET = 2000
_OLE_MAGIC = b"\xd0\xcf\x11\xe0"
_HEADER_SCAN = 25

Row = list[object]
Span = tuple[int, int]  # rowspan, colspan
SpanRow = list[Span]


@dataclass
class Grid:
    """Cell values plus the merge span that covers each cell."""

    rows: list[Row] = field(default_factory=list)
    spans: list[SpanRow] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.rows)


@dataclass(frozen=True)
class Block:
    """One table inside a sheet: section title, header band, data."""

    section: str
    headers: tuple[Row, ...]
    header_spans: tuple[SpanRow, ...]
    data: tuple[Row, ...]
    data_spans: tuple[SpanRow, ...]


@dataclass(frozen=True)
class Fact:
    """One retrievable statement."""

    section: str
    spatial: str
    prose: str


def extract(content: bytes, filename: str = "") -> ExtractedDocument:
    """Extract every sheet, including hidden ones.

    `filename` is copied into each fact as ``FILE``. The loader may fill
    that slot later when extraction ran without a name.
    """
    if not content:
        return ExtractedDocument(
            blocks=(), backend="pandas", warnings=("empty spreadsheet",)
        )

    try:
        sheets, backend, warnings = _read_sheets(content)
    except Exception as exc:  # noqa: BLE001 - xlrd and openpyxl raise their own types
        logger.warning("Unreadable spreadsheet: %s", exc)
        return ExtractedDocument(
            blocks=(),
            backend="pandas",
            warnings=(f"unreadable spreadsheet: {exc}",),
        )

    blocks: list[TextBlock] = []
    for title, grid, truncated in sheets:
        if truncated:
            warnings.append(f"sheet {title!r}: truncated at {MAX_ROWS_PER_SHEET} rows")
        text = _sheet_text(grid, title, filename)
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


def _read_sheets(content: bytes) -> tuple[list[tuple[str, Grid, bool]], str, list[str]]:
    if content.startswith(_OLE_MAGIC):
        sheets, warnings = _read_xls(content)
        return sheets, "pandas+xlrd", warnings

    warnings: list[str] = []
    sheets: list[tuple[str, Grid, bool]] = []
    workbook = load_workbook(io.BytesIO(content), data_only=True, keep_links=False)
    try:
        for name in workbook.sheetnames:
            sheet = workbook[name]
            if not hasattr(sheet, "iter_rows"):
                warnings.append(f"sheet {name!r}: not a worksheet")
                continue
            rows: list[Row] = []
            truncated = False
            for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if row_index > MAX_ROWS_PER_SHEET:
                    truncated = True
                    break
                rows.append(list(row))
            grid = Grid(rows=rows, spans=_unit_spans(rows))
            ranges = getattr(getattr(sheet, "merged_cells", None), "ranges", ())
            _expand_xlsx_merges(grid, ranges)
            sheets.append((name, grid, truncated))
    finally:
        workbook.close()
    return sheets, "pandas+openpyxl", warnings


def _read_xls(content: bytes) -> tuple[list[tuple[str, Grid, bool]], list[str]]:
    """Read a BIFF workbook with xlrd. Merge ranges are half-open."""
    import xlrd

    book = xlrd.open_workbook(file_contents=content)
    sheets: list[tuple[str, Grid, bool]] = []
    warnings: list[str] = []
    for name in book.sheet_names():
        sheet = book.sheet_by_name(name)
        truncated = sheet.nrows > MAX_ROWS_PER_SHEET
        limit = min(sheet.nrows, MAX_ROWS_PER_SHEET)
        rows = [
            [sheet.cell_value(row, column) for column in range(sheet.ncols)]
            for row in range(limit)
        ]
        grid = Grid(rows=rows, spans=_unit_spans(rows))
        _expand_xls_merges(grid, getattr(sheet, "merged_cells", ()))
        sheets.append((name, grid, truncated))
    return sheets, warnings


def _unit_spans(rows: list[Row]) -> list[SpanRow]:
    width = max((len(row) for row in rows), default=0)
    return [[(1, 1) for _ in range(width)] for _ in rows]


def _expand_xlsx_merges(grid: Grid, ranges) -> None:
    """Copy the top-left value across each merged range and record its span."""
    _pad(grid)
    width = _width(grid.rows)
    for merged in ranges:
        min_col, min_row, max_col, max_row = merged.bounds
        _paint_merge(
            grid,
            min_row - 1,
            min_col - 1,
            min(max_row, len(grid.rows)) - 1,
            min(max_col, width) - 1,
        )


def _expand_xls_merges(grid: Grid, ranges) -> None:
    """xlrd ranges are half-open: ``(rlo, rhi, clo, chi)``."""
    _pad(grid)
    width = _width(grid.rows)
    for rlo, rhi, clo, chi in ranges:
        _paint_merge(
            grid,
            rlo,
            clo,
            min(rhi, len(grid.rows)) - 1,
            min(chi, width) - 1,
        )


def _paint_merge(grid: Grid, row0: int, col0: int, row1: int, col1: int) -> None:
    if row0 >= len(grid.rows) or col0 >= _width(grid.rows) or row1 < row0 or col1 < col0:
        return
    value = grid.rows[row0][col0]
    rowspan = row1 - row0 + 1
    colspan = col1 - col0 + 1
    for row_index in range(row0, row1 + 1):
        for column in range(col0, col1 + 1):
            grid.rows[row_index][column] = value
            grid.spans[row_index][column] = (rowspan, colspan)


def _pad(grid: Grid) -> None:
    width = _width(grid.rows)
    for row, span in zip(grid.rows, grid.spans, strict=True):
        if len(row) < width:
            row.extend([None] * (width - len(row)))
        if len(span) < width:
            span.extend([(1, 1)] * (width - len(span)))


def _used_columns(grid: Grid) -> Grid:
    """Drop columns that have no value anywhere, including interior gaps.

    A label that used to sit in column N keeps its place among the columns
    that actually hold data, so the extractor never invents a name from the
    spreadsheet index.
    """
    _pad(grid)
    width = _width(grid.rows)
    keep = [
        index
        for index in range(width)
        if any(index < len(row) and not _blank(row[index]) for row in grid.rows)
    ]
    if not keep:
        return Grid()
    return Grid(
        rows=[[row[index] for index in keep] for row in grid.rows],
        spans=[[span[index] for index in keep] for span in grid.spans],
    )


def _side_by_side(grid: Grid) -> list[Grid]:
    """Split a sheet where a one- or two-column gutter separates two tables.

    A wide hole stays inside one table: dropping those empty columns later
    keeps a sparse row intact. A narrow gutter with a dense table on each
    side is a second table, parsed on its own so its headers are not zipped
    onto the first table's rows.
    """
    _pad(grid)
    width = _width(grid.rows)
    occupied = [
        index
        for index in range(width)
        if any(not _blank(row[index]) for row in grid.rows)
    ]
    if not occupied:
        return []
    runs: list[list[int]] = [[occupied[0]]]
    for previous, nxt in itertools.pairwise(occupied):
        gap = nxt - previous - 1
        right = sum(1 for index in occupied if nxt <= index <= nxt + 6)
        if gap in (1, 2) and len(runs[-1]) >= 2 and right >= 2:
            runs.append([nxt])
        else:
            runs[-1].append(nxt)
    return [_take_columns(grid, run) for run in runs]


def _take_columns(grid: Grid, indexes: list[int]) -> Grid:
    return Grid(
        rows=[[row[index] for index in indexes] for row in grid.rows],
        spans=[[span[index] for index in indexes] for span in grid.spans],
    )


def _sheet_text(grid: Grid, title: str, filename: str) -> str:
    """Summary fact, then one fact per datum. Facts are separated by a blank line."""
    blocks: list[Block] = []
    for segment in _side_by_side(grid):
        blocks.extend(_blocks(_used_columns(segment)))
    if not blocks:
        return ""

    groups: list[str] = []
    facts: list[Fact] = []
    data_rows = 0
    for block in blocks:
        paths = _column_paths(block.headers, _block_width(block))
        group = _column_group(paths)
        if group:
            groups.append(group)
        data_rows += len(block.data)
        facts.extend(_facts_for_block(block, paths))

    if not facts and not groups:
        return ""

    columns = ", ".join(f"({group})" for group in groups)
    summary = Fact(
        section="",
        spatial=f"columns: {columns}" if columns else "columns:",
        prose=f"Summary: Sheet containing columns {columns}. Total rows: {data_rows}.",
    )
    rendered = [_render(filename, title, summary), *(_render(filename, title, fact) for fact in facts)]
    return "\n\n".join(rendered)


def _render(filename: str, sheet: str, fact: Fact) -> str:
    prefix = (
        f"[FILE: {_meta(filename)} | SHEET: {_meta(sheet)} | "
        f"SECTION_CONTEXT: {_meta(fact.section)} | "
        f"SPATIAL_HEADERS: {{{_meta(fact.spatial)}}}]"
    )
    return f"{prefix}\n{fact.prose}"


def _blocks(grid: Grid) -> list[Block]:
    """Walk the sheet top to bottom and cut it into typed tables."""
    blocks: list[Block] = []
    preamble_headers: list[Row] = []
    preamble_spans: list[SpanRow] = []
    pending_section = ""
    carried_headers: list[Row] = []
    carried_spans: list[SpanRow] = []
    last_section = ""

    for region_rows, region_spans in _regions(grid):
        if _is_preamble(region_rows, region_spans):
            section, headers, header_spans = _preamble_parts(region_rows, region_spans)
            if section:
                pending_section = section
            preamble_headers.extend(headers)
            preamble_spans.extend(header_spans)
            continue

        # A title that sat above a blank line belongs to the next table.
        # A headerless continuation keeps the previous section. A new header
        # starts clean, so two stacked tables do not share a caption.
        own_header = _header_index(region_rows) is not None
        seed = pending_section
        if not own_header and not seed:
            seed = last_section
        pending_section = ""

        produced = _blocks_in_region(
            region_rows,
            region_spans,
            seed,
            preamble_headers,
            preamble_spans,
            carried_headers,
            carried_spans,
        )
        preamble_headers = []
        preamble_spans = []
        for block in produced:
            if block.data and block.headers:
                blocks.append(block)
                last_section = block.section
                carried_headers = list(block.headers)
                carried_spans = list(block.header_spans)
    return blocks


def _regions(grid: Grid) -> list[tuple[list[Row], list[SpanRow]]]:
    """Contiguous non-blank row bands."""
    regions: list[tuple[list[Row], list[SpanRow]]] = []
    cursor = 0
    rows, spans = grid.rows, grid.spans
    while cursor < len(rows):
        while cursor < len(rows) and _row_blank(rows[cursor]):
            cursor += 1
        if cursor >= len(rows):
            break
        start = cursor
        while cursor < len(rows) and not _row_blank(rows[cursor]):
            cursor += 1
        regions.append((rows[start:cursor], spans[start:cursor]))
    return regions


def _is_preamble(rows: list[Row], spans: list[SpanRow]) -> bool:
    """A band with no data body: titles and grouped banners only.

    A normal header row (distinct field names, no repeated groups) is not a
    preamble. It stays with the region splitter so a header is not glued to
    the next table's header.
    """
    if not rows:
        return False
    nonempty = [
        (row, span)
        for row, span in zip(rows, spans, strict=True)
        if not _row_blank(row)
    ]
    # Two or more single-cell rows are a one-column table, not a caption.
    if len(nonempty) >= 2 and all(
        _filled(row) <= 1 and not _is_grouped(row, span) for row, span in nonempty
    ):
        return False
    saw_banner = False
    for row, span in zip(rows, spans, strict=True):
        if _row_blank(row):
            continue
        if _numeric_row(row):
            return False
        if _unique_labels(row) <= 1 or _is_grouped(row, span):
            saw_banner = True
            continue
        return False
    return saw_banner


def _preamble_parts(
    rows: list[Row], spans: list[SpanRow]
) -> tuple[str, list[Row], list[SpanRow]]:
    """Split a preamble into a section title and grouped header rows."""
    section: list[str] = []
    headers: list[Row] = []
    header_spans: list[SpanRow] = []
    for row, span in zip(rows, spans, strict=True):
        if _row_blank(row):
            continue
        if _is_grouped(row, span) and _unique_labels(row) >= 2:
            headers.append(row)
            header_spans.append(span)
            continue
        text = _first_text(row)
        if text:
            section.append(text)
    return " > ".join(section), headers, header_spans


def _blocks_in_region(
    rows: list[Row],
    spans: list[SpanRow],
    inherited_section: str,
    preamble_headers: list[Row],
    preamble_spans: list[SpanRow],
    carried_headers: list[Row],
    carried_spans: list[SpanRow],
) -> list[Block]:
    """Cut one non-blank band into one or more tables."""
    blocks: list[Block] = []
    section_parts: list[str] = [inherited_section] if inherited_section else []
    offset = 0
    extra_headers = list(preamble_headers)
    extra_spans = list(preamble_spans)

    while offset < len(rows):
        rest_rows = rows[offset:]
        rest_spans = spans[offset:]
        header_at = _header_index(rest_rows)

        if header_at is None:
            headers = extra_headers or carried_headers
            header_spans = extra_spans or carried_spans
            if headers and _can_inherit(rest_rows, _width(headers)):
                blocks.append(
                    Block(
                        section=" > ".join(part for part in section_parts if part),
                        headers=tuple(headers),
                        header_spans=tuple(header_spans),
                        data=tuple(rest_rows),
                        data_spans=tuple(rest_spans),
                    )
                )
            extra_headers = []
            extra_spans = []
            break

        section_parts.extend(_section_titles(rest_rows[:header_at]))
        band_rows, band_spans = _pair_band(
            extra_headers,
            extra_spans,
            rest_rows[: header_at + 1],
            rest_spans[: header_at + 1],
        )
        end = header_at + 1
        while end < len(rest_rows) and _is_subheader(
            rest_rows[end], band_rows[-1], band_spans[-1]
        ):
            band_rows.append(rest_rows[end])
            band_spans.append(rest_spans[end])
            end += 1

        data: list[Row] = []
        data_spans: list[SpanRow] = []
        cursor = end
        restarted = False
        while cursor < len(rest_rows):
            nxt = rest_rows[cursor + 1] if cursor + 1 < len(rest_rows) else None
            if data and _is_full_width_title(rest_rows[cursor], nxt):
                restarted = True
                break
            if data and _starts_new_table(rest_rows[cursor], nxt):
                restarted = True
                break
            data.append(rest_rows[cursor])
            data_spans.append(rest_spans[cursor])
            cursor += 1

        if data:
            blocks.append(
                Block(
                    section=" > ".join(part for part in section_parts if part),
                    headers=tuple(band_rows),
                    header_spans=tuple(band_spans),
                    data=tuple(data),
                    data_spans=tuple(data_spans),
                )
            )
        extra_headers = []
        extra_spans = []
        if not restarted:
            break
        # A title row opens a new section; a header row keeps the current one.
        if _is_full_width_title(
            rest_rows[cursor],
            rest_rows[cursor + 1] if cursor + 1 < len(rest_rows) else None,
        ):
            section_parts = [_dominant_label(rest_rows[cursor])[0]]
            offset += cursor + 1
        else:
            offset += cursor
    return [block for block in blocks if not _is_title_stub(block)]


def _pair_band(
    extra_headers: list[Row],
    extra_spans: list[SpanRow],
    above_and_leaf: list[Row],
    above_spans: list[SpanRow],
) -> tuple[list[Row], list[SpanRow]]:
    """Header band: preamble groups, then non-title rows above the leaf, then the leaf."""
    if not above_and_leaf:
        return list(extra_headers), list(extra_spans)
    leaf_row, leaf_span = above_and_leaf[-1], above_spans[-1]
    ancestors = _ancestor_headers(above_and_leaf[:-1], above_spans[:-1])
    ancestor_spans = [
        span
        for row, span in zip(above_and_leaf[:-1], above_spans[:-1], strict=True)
        if _keep_ancestor(row, span)
    ]
    return (
        [*extra_headers, *ancestors, leaf_row],
        [*extra_spans, *ancestor_spans, leaf_span],
    )


def _section_titles(rows: list[Row]) -> list[str]:
    titles: list[str] = []
    for row in rows:
        if _numeric_row(row) or _unique_labels(row) != 1:
            continue
        # A partial group banner is a column header, not the block title.
        if 1 < _filled(row) < len(row):
            continue
        text = _first_text(row)
        if text:
            titles.append(text)
    return titles


def _ancestor_headers(rows: list[Row], spans: list[SpanRow]) -> list[Row]:
    return [row for row, span in zip(rows, spans, strict=True) if _keep_ancestor(row, span)]


def _keep_ancestor(row: Row, span: SpanRow) -> bool:
    """A row above the leaf header joins the column path when it names groups.

    A single label in one cell, or the same label across the whole row, is a
    section title. A label that covers only some columns is a group banner
    and stays in the column path.
    """
    if _row_blank(row) or _numeric_row(row):
        return False
    if _unique_labels(row) <= 1:
        return _is_partial_banner(row, span)
    # Only a repeated group banner belongs above the leaf header. A plain
    # label row is either the leaf itself or a data row, not another level.
    return _is_grouped(row, span)


def _is_partial_banner(row: Row, span: SpanRow) -> bool:
    """One repeated label that leaves at least one column of this row empty."""
    if _unique_labels(row) != 1 or not _is_grouped(row, span):
        return False
    # A caption merged across the whole table is a section title. A banner
    # that covers only a run of columns is a parent in the column path.
    if not row or _filled(row) >= len(row) * 0.85:
        return False
    return _filled(row) > 1


def _can_inherit(rows: list[Row], header_width: int) -> bool:
    """Continuation data must actually occupy the carried table."""
    if header_width <= 1:
        return any(not _row_blank(row) for row in rows)
    return any(_filled(row) >= 2 for row in rows)


def _facts_for_block(block: Block, paths: list[str]) -> list[Fact]:
    width = len(paths)
    data = [_fit(row, width) for row in block.data]
    spans = [_fit_span(span, width) for span in block.data_spans]
    if _is_column_list(paths, data):
        return _column_list_facts(block.section, paths, data)
    stub = _stub_width(data)
    if stub and _rest_is_matrix_body(data, stub):
        return _matrix_facts(block.section, paths, data, stub)
    return _record_facts(block.section, paths, data, spans)


def _is_column_list(paths: list[str], data: list[Row]) -> bool:
    """Side-by-side lists: long column titles, short items, same kind of cell.

    A record table fails this because its field names are short. A calendar
    fails it because the slot labels are not longer than the cell values.
    """
    leaves = [path.split(" > ")[-1] for path in paths if path]
    if len(leaves) < 3 or len(data) < 2:
        return False
    body, _count = _without_count_row(data)
    if len(body) < 1:
        return False
    values = [_cell(value) for row in body for value in row if not _blank(value) and not _is_number(value)]
    if len(values) < 3:
        return False
    if _header_median(leaves) < _median_int([len(value) for value in values]) + 5:
        return False
    nonempty = [value for row in body for value in row if not _blank(value)]
    numeric = sum(1 for value in nonempty if _is_number(value))
    return bool(nonempty) and numeric / len(nonempty) <= 0.2


def _column_list_facts(section: str, paths: list[str], data: list[Row]) -> list[Fact]:
    body, count_row = _without_count_row(data)
    facts: list[Fact] = []
    for index, path in enumerate(paths):
        if not path:
            continue
        members = [
            _cell(row[index])
            for row in body
            if index < len(row) and not _blank(row[index])
        ]
        total = ""
        if count_row is not None and index < len(count_row) and _is_number(count_row[index]):
            total = _cell(count_row[index])
        if not members and not total:
            continue
        listed = ", ".join(members)
        prose = f"Column {path} contains: {listed}." if listed else f"Column {path}."
        if total:
            prose += f" Total: {total}."
        facts.append(Fact(section=section, spatial=f"column: {path}", prose=prose))
    return facts


def _without_count_row(data: list[Row]) -> tuple[list[Row], Row | None]:
    """A last row that is mostly numbers is a per-column total, not an item."""
    if len(data) >= 2 and _numeric_ratio_row(data[-1]) >= 0.6:
        return data[:-1], data[-1]
    return data, None


def _matrix_facts(section: str, paths: list[str], data: list[Row], stub: int) -> list[Fact]:
    """One fact per occupied intersection of the row key and a value column."""
    facts: list[Fact] = []
    for row in data:
        row_path = _row_path(row[:stub])
        if not row_path:
            continue
        for index in range(stub, len(paths)):
            if index >= len(row) or _blank(row[index]) or not paths[index]:
                continue
            value = _cell(row[index])
            facts.append(
                Fact(
                    section=section,
                    spatial=f"row: {row_path}, column: {paths[index]}",
                    prose=f"Row {row_path}, column {paths[index]}: {value}.",
                )
            )
    return facts


def _record_facts(
    section: str, paths: list[str], data: list[Row], spans: list[SpanRow]
) -> list[Fact]:
    """One fact per data row. Vertical merges on the left become the section."""
    facts: list[Fact] = []
    for row, span in zip(data, spans, strict=True):
        parents = _left_parents(row, span, paths)
        keys: list[str] = []
        pairs: list[tuple[str, str]] = []
        for index, path in enumerate(paths):
            if index >= len(row) or _blank(row[index]):
                continue
            text = _cell(row[index])
            if not path:
                # A leading cell with no column name is the row's identity
                # (the corner of a matrix that was stored as one record).
                keys.append(text)
                continue
            pairs.append((path, text))
        if not pairs:
            continue
        spatial = ", ".join(f"{header}: {value}" for header, value in pairs)
        prose = " ".join(f"{header} is {value}." for header, value in pairs)
        if keys:
            identity = " / ".join(keys)
            spatial = f"row: {identity}, {spatial}"
            prose = f"{identity}: {prose}"
        fact_section = section
        if parents:
            parent = " > ".join(parents)
            fact_section = f"{section} > {parent}" if section else parent
        facts.append(Fact(section=fact_section, spatial=spatial, prose=prose))
    return facts


def _left_parents(row: Row, span: SpanRow, paths: list[str]) -> list[str]:
    """Values of a leading vertical merge, outermost parent first."""
    parents: list[str] = []
    for index, value in enumerate(row):
        rowspan = span[index][0] if index < len(span) else 1
        if rowspan <= 1:
            break
        if _blank(value):
            continue
        text = _cell(value)
        label = paths[index].split(" > ")[-1] if index < len(paths) and paths[index] else ""
        parents.append(f"{label}: {text}" if label else text)
    return parents


def _stub_width(data: list[Row]) -> int:
    """How many leading columns identify the row rather than hold a measure.

    An id column is numeric. A row label is nearly unique down the column.
    The columns to the right must then look like a value grid. Field-like
    columns (several unique text columns in a row) stay in the record layout.
    """
    if len(data) < 2:
        return 0
    width = _width(data)
    if width < 3:
        return 0
    stub = 0
    while stub < width - 2 and _numeric_ratio(data, stub) >= 0.6:
        stub += 1
        if stub > 2:
            break
    while stub < width - 2 and _column_uniqueness(data, stub) >= 0.75 and _label_ratio(data, stub) >= 0.5:
        nxt = stub + 1
        if _column_uniqueness(data, nxt) >= 0.75 and _numeric_ratio(data, nxt) < 0.5:
            break
        stub += 1
    if stub == 0 and _label_ratio(data, 0) >= 0.5 and _rest_is_matrix_body(data, 1):
        return 1
    if stub >= 1 and _rest_is_matrix_body(data, stub):
        return stub
    return 0


def _rest_is_matrix_body(data: list[Row], stub: int) -> bool:
    """True when most value columns are measures or a small repeated vocabulary.

    Pooling every cell would call a record table a matrix whenever a few
    columns (a day, a yes/no) repeat. Each column is judged on its own.
    """
    width = _width(data)
    if width - stub < 2:
        return False
    measured = 0
    occupied = 0
    for column in range(stub, width):
        values = [
            row[column]
            for row in data
            if column < len(row) and not _blank(row[column])
        ]
        if len(values) < 2:
            continue
        occupied += 1
        numeric = sum(1 for value in values if _is_number(value)) / len(values)
        if numeric >= 0.6:
            measured += 1
            continue
        texts = [_cell(value) for value in values if not _is_number(value)]
        if not texts:
            continue
        short = _median_int([len(text) for text in texts]) <= 20
        if len(set(texts)) / len(texts) <= 0.45 and short:
            measured += 1
    if occupied < 2:
        return False
    return measured / occupied >= 0.7


def _row_path(cells: Row) -> str:
    parts = [_cell(value) for value in cells if not _blank(value)]
    return " / ".join(parts)


def _column_paths(header_rows: tuple[Row, ...] | list[Row], width: int) -> list[str]:
    """Top-to-bottom header path per column.

    Merged cells are already filled, so a blank is a real gap: it must not
    inherit the label to its left. A one-cell caption is skipped when the
    band also has a real header; on a one-column sheet that caption is the
    header and is kept.
    """
    prepared: list[tuple[Row, bool]] = []
    for row in header_rows:
        fitted = _fit(row, width)
        texts = {_cell(value) for value in fitted if not _blank(value)}
        leaked = len(texts) <= 1 and not _has_repeated_adjacent(row)
        prepared.append((fitted, leaked))
    if any(not leaked for _fitted, leaked in prepared):
        prepared = [item for item in prepared if not item[1]]

    paths: list[list[str]] = [[] for _ in range(width)]
    for fitted, _leaked in prepared:
        for index, value in enumerate(fitted):
            if _blank(value):
                continue
            text = _cell(value)
            if paths[index] and paths[index][-1] == text:
                continue
            paths[index].append(text)
    return [" > ".join(parts) for parts in paths]


def _column_group(paths: list[str]) -> str:
    leaves: list[str] = []
    for path in paths:
        if not path:
            continue
        leaf = path.split(" > ")[-1]
        if leaf not in leaves:
            leaves.append(leaf)
    return ", ".join(leaves)


def _block_width(block: Block) -> int:
    rows = [*block.headers, *block.data]
    return _width(rows)


def _is_title_stub(block: Block) -> bool:
    """A leftover title or a lone number above the real table, not records."""
    paths = [path for path in _column_paths(block.headers, _block_width(block)) if path]
    if len(set(paths)) > 1 or len(block.data) > 3:
        return False
    values = [value for row in block.data for value in row if not _blank(value)]
    return bool(values) and all(not _is_label(value) for value in values)


def _header_index(region: list[Row]) -> int | None:
    """First band of column labels, not the first non-empty row.

    A title or a year is skipped. Two or more labels win over a one-cell
    title. When that first match is only a grouped banner, a stronger column
    row a little lower (the one followed by real records) replaces it.
    """
    found = _first_header(region, min_unique=2)
    if found is None:
        found = _first_header(region, min_unique=1)
    if found is None or not _has_repeated_adjacent(region[found]):
        return found
    best = found
    nxt = region[found + 1] if found + 1 < len(region) else None
    best_score = _header_score(region[found], nxt)
    for index in range(found + 1, min(len(region), found + 5)):
        row = region[index]
        following = region[index + 1] if index + 1 < len(region) else None
        if _looks_like_record(row):
            break
        score = _header_score(row, following)
        if _has_repeated_adjacent(row):
            if score > best_score:
                best = index
                best_score = score
            continue
        # First row that is not itself a banner: the column names under it.
        if score > best_score:
            best = index
        break
    return best


def _first_header(region: list[Row], min_unique: int) -> int | None:
    if not region:
        return None
    limit = min(len(region), _HEADER_SCAN)
    for index in range(limit):
        nxt = region[index + 1] if index + 1 < len(region) else None
        following = region[index + 2] if index + 2 < len(region) else None
        if _unique_labels(region[index]) < min_unique:
            continue
        score = _header_score(region[index], nxt)
        if score <= 1.5:
            continue
        if nxt is not None and _header_score(nxt, following) > score:
            continue
        return index
    return None


def _header_score(row: Row, nxt: Row | None) -> float:
    values = [value for value in row if not _blank(value)]
    if not values or _is_banner(row) or _looks_like_data_label_row(row):
        return 0.0
    # A paragraph is a note, not a column name. Field names and group titles
    # stay under this cap; they are often a sentence fragment, not an essay.
    if _median_len(row) > 80:
        return 0.0
    labels = [_cell(value) for value in values if _is_label(value)]
    unique = len(set(labels))
    numeric = len(values) - len(labels)
    if unique == 0:
        return 0.0
    score = unique * 2.0 - numeric
    score += _filled(row) * 0.25
    if nxt is None or _row_blank(nxt):
        return score
    if not _looks_like_record(nxt):
        if _filled(nxt) > _filled(row):
            score -= 2.0
        return score
    score += 3.0
    return score


def _is_subheader(row: Row, previous: Row, previous_span: SpanRow) -> bool:
    """A repeating axis under a grouped banner, with the corner cell empty.

    Slots under a day banner match. The next row, whose first cell names a
    person or a task, is data: repeating status words must not pull it up
    into the header.
    """
    if not row or not _blank(row[0]):
        return False
    if not _is_grouped(previous, previous_span) or not _is_axis_row(row):
        return False
    if _median_len(row) > 28:
        return False
    texts = [_cell(value) for value in row if not _blank(value)]
    if len(texts) < 2:
        return False
    return len(texts) - len(set(texts)) >= 1


def _is_full_width_title(row: Row, nxt: Row | None) -> bool:
    """A caption row that opens the next table.

    One label, or one label that covers most of a merged row even when a
    neighbouring cell holds a note. A short repeated token is not a caption.
    """
    if nxt is None or _numeric_row(row):
        return False
    label, share = _dominant_label(row)
    if not label:
        return False
    if _filled(row) == 1:
        return len(label) >= 12 and _unique_labels(nxt) >= 3
    wide = len(row) > 0 and _filled(row) >= len(row) * 0.5
    return wide and share >= 0.7 and len(label) >= 8 and _unique_labels(nxt) >= 2


def _dominant_label(row: Row) -> tuple[str, float]:
    texts = [_cell(value) for value in row if not _blank(value)]
    if not texts:
        return "", 0.0
    best = max(set(texts), key=texts.count)
    return best, texts.count(best) / len(texts)


def _is_grouped(row: Row, span: SpanRow) -> bool:
    if _has_repeated_adjacent(row):
        return True
    return any(colspan > 1 for _rowspan, colspan in span)


def _has_repeated_adjacent(row: Row) -> bool:
    previous = ""
    for value in row:
        if _blank(value):
            previous = ""
            continue
        text = _cell(value)
        if text and text == previous:
            return True
        previous = text
    return False


def _starts_new_table(row: Row, nxt: Row | None) -> bool:
    """A label row followed by a record is the start of the next table."""
    if nxt is None or not _is_header_row(row):
        return False
    return not _is_header_row(nxt)


def _is_banner(row: Row) -> bool:
    """The same label repeated in two or more cells (a merged caption)."""
    values = [_cell(value) for value in row if not _blank(value)]
    return len(values) >= 2 and len(set(values)) == 1


def _is_header_row(row: Row) -> bool:
    """A field-name row: short labels, not a data row that happens to be text.

    Phone numbers and long task sentences fail this, so a contact list or a
    task list is not split into a new table at an arbitrary record.
    """
    values = [value for value in row if not _blank(value)]
    if not values or not all(_is_label(value) for value in values):
        return False
    if _looks_like_data_label_row(row):
        return False
    texts = [_cell(value) for value in values]
    return _median_int([len(text) for text in texts]) <= 28


def _looks_like_data_label_row(row: Row) -> bool:
    """A phone or a row of paragraphs, not a header that contains one note.

    One long cell must not discard the rest of a column-title row. A cell
    with six or more digits is an id or a phone sitting in a data record.
    """
    texts = [value.strip() for value in row if isinstance(value, str) and value.strip()]
    if not texts:
        return False
    if any(sum(character.isdigit() for character in text) >= 6 for text in texts):
        return True
    long = sum(len(text) > 48 for text in texts)
    return long / len(texts) >= 0.5


def _is_axis_row(row: Row) -> bool:
    values = [value for value in row if not _blank(value)]
    return bool(values) and all(_is_label(value) for value in values)


def _looks_like_record(row: Row) -> bool:
    values = [value for value in row if not _blank(value)]
    if not values:
        return False
    return not all(_is_label(value) for value in values)


def _numeric_row(row: Row) -> bool:
    values = [value for value in row if not _blank(value)]
    return bool(values) and all(_is_number(value) for value in values)


def _unique_labels(row: Row) -> int:
    return len({_cell(value) for value in row if _is_label(value)})


def _is_label(value: object) -> bool:
    if isinstance(value, datetime):
        return True
    if isinstance(value, date):
        return True
    return isinstance(value, str) and not value.strip().isdigit()


def _is_number(value: object) -> bool:
    if isinstance(value, bool) or _blank(value):
        return False
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _column_uniqueness(rows: list[Row], column: int) -> float:
    values = [_cell(row[column]) for row in rows if column < len(row) and not _blank(row[column])]
    if not values:
        return 1.0
    return len(set(values)) / len(values)


def _label_ratio(rows: list[Row], column: int) -> float:
    values = [row[column] for row in rows if column < len(row) and not _blank(row[column])]
    if not values:
        return 0.0
    return sum(1 for value in values if _is_label(value)) / len(values)


def _numeric_ratio(rows: list[Row], column: int) -> float:
    values = [row[column] for row in rows if column < len(row) and not _blank(row[column])]
    if not values:
        return 0.0
    return sum(1 for value in values if _is_number(value)) / len(values)


def _numeric_ratio_row(row: Row) -> float:
    values = [value for value in row if not _blank(value)]
    if not values:
        return 0.0
    return sum(1 for value in values if _is_number(value)) / len(values)


def _header_median(labels: list[str]) -> int:
    return _median_int([len(label) for label in labels])


def _median_len(row: Row) -> int:
    texts = [_cell(value) for value in row if not _blank(value)]
    if not texts:
        return 0
    return _median_int([len(text) for text in texts])


def _median_int(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _filled(row: Row) -> int:
    return sum(1 for value in row if not _blank(value))


def _first_text(row: Row) -> str:
    for value in row:
        if not _blank(value):
            return _cell(value)
    return ""


def _fit(row: Row, width: int) -> Row:
    fitted = list(row[:width])
    if len(fitted) < width:
        fitted.extend([None] * (width - len(fitted)))
    return fitted


def _fit_span(span: SpanRow, width: int) -> SpanRow:
    fitted = list(span[:width])
    if len(fitted) < width:
        fitted.extend([(1, 1)] * (width - len(fitted)))
    return fitted


def _width(rows: list[Row] | tuple[Row, ...]) -> int:
    return max((len(row) for row in rows), default=0)


def _meta(value: str) -> str:
    """Keep `|` and newlines out of the prefix so the four fields stay parseable."""
    return " ".join(value.replace("|", "/").replace("{", "(").replace("}", ")").split())


def _cell(value: object) -> str:
    if isinstance(value, datetime):
        if value.hour or value.minute or value.second:
            return value.strftime("%Y-%m-%d %H:%M")
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, str):
        return " ".join(value.replace("\r", "\n").split())
    return str(value).strip()


def _row_blank(row: Row) -> bool:
    return all(_blank(value) for value in row)


def _blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()
