"""DNI redaction and spreadsheet extraction.

Redaction is checked at both choke points: `extract` (so artifacts are clean)
and `chunk_blocks` (so an older artifact cannot be embedded raw).
"""

from __future__ import annotations

import io
from pathlib import Path

from openpyxl import Workbook

from ingestion.chunking import chunk_blocks
from ingestion.cleaners.pii import PLACEHOLDER, sanitize_text
from ingestion.extraction import extract
from ingestion.extraction.spreadsheet import extract as extract_sheet
from ingestion.gdrive.models import DownloadedFile, DriveFile

# 12345678 % 23 == 14 -> Z. 0 % 23 == 0 -> T, so the NIE prefix X maps to 0.
_DNI = "12345678Z"
_NIE = "X0000000T"


def test_sanitize_text_covers_common_dni_and_nie_layouts() -> None:
    raw = (
        f"DNI {_DNI}, amb punts 12.345.678-Z, amb espais 12 345 678 Z, "
        f"NIE {_NIE}, amb guions X-0000000-T."
    )
    cleaned = sanitize_text(raw)

    assert _DNI not in cleaned
    assert "12.345.678" not in cleaned
    assert "X0000000" not in cleaned
    assert "X-0000000" not in cleaned
    assert cleaned.count(PLACEHOLDER) == 5


def test_invalid_control_letter_is_not_redacted() -> None:
    assert sanitize_text("referència 12345678A") == "referència 12345678A"
    assert sanitize_text("import 12345678") == "import 12345678"


def test_extract_redacts_before_the_record_is_written() -> None:
    downloaded = DownloadedFile(
        file=DriveFile(
            id="file-1",
            name="llista.txt",
            mime_type="text/plain",
            web_view_link=None,
            created_time=None,
            modified_time=None,
            size_bytes=None,
            md5_checksum=None,
            parent_id=None,
            breadcrumbs=("marti",),
        ),
        content=f"El soci té el DNI {_DNI}.".encode(),
        effective_mime_type="text/plain",
        export_mime_type=None,
        sha256="ab" * 32,
    )

    extracted = extract(downloaded)

    assert extracted.blocks[0].text == f"El soci té el DNI {PLACEHOLDER}."
    assert _DNI not in extracted.text


def test_chunking_redacts_text_that_was_extracted_earlier() -> None:
    chunks = chunk_blocks(
        [
            {
                "order": 0,
                "text": f"Titular {_DNI}",
                "heading": f"Fitxa {_NIE}",
                "locator": {"page": 1},
            }
        ],
        max_tokens=50,
        overlap_tokens=0,
        count_tokens=lambda text: max(1, len(text) // 4),
    )

    assert chunks[0].text == f"Titular {PLACEHOLDER}"
    assert chunks[0].heading == f"Fitxa {PLACEHOLDER}"


def test_xlsx_rows_keep_column_names_and_dni_is_redacted() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Socis"
    sheet.append(["Nom", "DNI", "Import"])
    sheet.append(["Anna", _DNI, 1250])
    sheet["D1"] = "=SUM(C2)"
    buffer = io.BytesIO()
    workbook.save(buffer)

    extracted = extract_sheet(buffer.getvalue())

    assert extracted.backend == "pandas+openpyxl"
    assert extracted.blocks[0].heading == "Socis"
    assert extracted.blocks[0].locator["sheet"] == "Socis"
    text = extracted.blocks[0].text
    assert "Nom: Anna" in text
    assert "Import: 1250" in text
    assert _DNI in text  # redaction happens in registry.extract, not the parser
    assert "=SUM" not in text


def test_registry_redacts_spreadsheet_cells() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Socis"
    sheet.append(["Nom", "DNI"])
    sheet.append(["Anna", f"12.345.678-{_DNI[-1]}"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    downloaded = DownloadedFile(
        file=DriveFile(
            id="file-2",
            name="socis.xlsx",
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            web_view_link=None,
            created_time=None,
            modified_time=None,
            size_bytes=None,
            md5_checksum=None,
            parent_id=None,
            breadcrumbs=(),
        ),
        content=buffer.getvalue(),
        effective_mime_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        export_mime_type=None,
        sha256="cd" * 32,
    )

    extracted = extract(downloaded)

    assert PLACEHOLDER in extracted.text
    assert "12345678" not in extracted.text.replace(PLACEHOLDER, "")
    assert "12.345.678" not in extracted.text


def test_empty_sheet_is_a_warning_not_a_crash() -> None:
    workbook = Workbook()
    workbook.active.title = "Buit"
    buffer = io.BytesIO()
    workbook.save(buffer)

    extracted = extract_sheet(buffer.getvalue())

    assert extracted.blocks == ()
    assert any("no extractable text" in warning for warning in extracted.warnings)


def test_corrupt_workbook_is_reported() -> None:
    extracted = extract_sheet(b"this is not a workbook")

    assert extracted.blocks == ()
    assert any("unreadable spreadsheet" in warning for warning in extracted.warnings)


def test_every_sheet_is_extracted_and_keeps_its_name_in_the_chunk() -> None:
    """A workbook like Foodtrucks 2024.xlsx must not stop at the active tab."""
    workbook = Workbook()
    first = workbook.active
    first.title = "Foodtrucks"
    first.append(["Nom", "Zona"])
    first.append(["Taco", "Nord"])
    second = workbook.create_sheet("Begudes")
    second.append(["Producte", "Preu"])
    second.append(["Aigua", 1])
    hidden = workbook.create_sheet("Intern")
    hidden.sheet_state = "hidden"
    hidden.append(["Nota"])
    hidden.append(["No publicar"])
    buffer = io.BytesIO()
    workbook.save(buffer)

    extracted = extract_sheet(buffer.getvalue())
    titles = [block.heading for block in extracted.blocks]
    assert titles == ["Foodtrucks", "Begudes", "Intern"]

    chunks = chunk_blocks(
        [block.as_dict() for block in extracted.blocks],
        max_tokens=40,
        overlap_tokens=0,
        count_tokens=lambda text: max(1, len(text) // 4),
    )
    indexed = "\n".join(chunk.text for chunk in chunks)
    assert "SHEET: Foodtrucks" in indexed and "Nom is Taco" in indexed and "Zona is Nord" in indexed
    assert "SHEET: Begudes" in indexed and "Producte is Aigua" in indexed and "Preu is 1" in indexed
    assert "SHEET: Intern" in indexed and "Nota is No publicar" in indexed


def test_xls_reads_every_sheet() -> None:
    content = (Path(__file__).parent / "fixtures" / "multisheet.xls").read_bytes()

    extracted = extract_sheet(content)

    assert [block.heading for block in extracted.blocks] == ["Foodtrucks", "Begudes"]
    text = extracted.text
    assert "SHEET: Foodtrucks" in text and "Nom is Taco" in text and "Zona is Nord" in text
    assert "SHEET: Begudes" in text and "Producte is Aigua" in text and "Preu is 1" in text


def test_sheet_summary_names_columns_and_skips_empty_cells() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Socis"
    sheet.append(["Nom", "Zona", "Nota"])
    sheet.append(["Taco", None, "ok"])
    sheet.append(["Anna", "Sud", None])
    buffer = io.BytesIO()
    workbook.save(buffer)

    extracted = extract_sheet(buffer.getvalue(), filename="socis.xlsx")
    text = extracted.blocks[0].text

    assert (
        "[FILE: socis.xlsx | SHEET: Socis | SECTION_CONTEXT:  | "
        "SPATIAL_HEADERS: {columns: (Nom, Zona, Nota)}]\n"
        "Summary: Sheet containing columns (Nom, Zona, Nota). Total rows: 2."
    ) in text
    assert "SPATIAL_HEADERS: {Nom: Taco, Nota: ok}" in text
    assert "Nom is Taco. Nota is ok." in text
    taco = text.split("Nom is Taco", 1)[1].split("Nom is Anna", 1)[0]
    assert "Zona is" not in taco
    assert "SPATIAL_HEADERS: {Nom: Anna, Zona: Sud}" in text
    assert "Nom is Anna. Zona is Sud." in text


def test_each_table_keeps_its_own_headers() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Festa"
    sheet.append(["Nom", "Zona"])
    sheet.append(["Taco", "Nord"])
    sheet.append([None, None])
    sheet.append(["Producte", "Preu"])
    sheet.append(["Aigua", 1])
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert (
        "Summary: Sheet containing columns (Nom, Zona), (Producte, Preu). "
        "Total rows: 2."
    ) in text
    assert "SHEET: Festa" in text
    assert "Nom is Taco" in text and "Zona is Nord" in text
    assert "Producte is Aigua" in text and "Preu is 1" in text
    assert "Nom is Aigua" not in text
    assert "Zona is 1" not in text


def test_stacked_tables_without_a_blank_row_are_split_on_the_new_header() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Festa"
    sheet.append(["Nom", "Zona"])
    sheet.append(["Taco", "Nord"])
    sheet.append(["Producte", "Preu"])
    sheet.append(["Aigua", 1])
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "Producte is Aigua" in text and "Preu is 1" in text
    assert "Nom is Aigua" not in text


def test_merged_header_labels_every_column_it_covers() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Menú"
    sheet["A1"] = "Nom"
    sheet.merge_cells("A1:B1")
    sheet["C1"] = "Preu"
    sheet["A2"] = "Anna"
    sheet["B2"] = "Bel"
    sheet["C2"] = 3
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "columns (Nom, Preu)" in text
    assert "Nom is Anna" in text and "Nom is Bel" in text and "Preu is 3" in text


def test_title_row_above_the_header_is_not_used_as_the_columns() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Festa"
    sheet.merge_cells("A1:B1")
    sheet["A1"] = "Pressupost"
    sheet["A2"] = "Nom"
    sheet["B2"] = "Zona"
    sheet["A3"] = "Taco"
    sheet["B3"] = "Nord"
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "columns (Nom, Zona)" in text
    assert "Pressupost" not in text.split("Summary:", 1)[-1].split("\n", 1)[0]
    assert "SECTION_CONTEXT: Pressupost" in text
    assert "Nom is Taco" in text and "Zona is Nord" in text


def test_summary_is_its_own_chunk_with_the_document_prefix() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Foodtrucks"
    sheet.append(["Nom", "Zona"])
    sheet.append(["Taco", "Nord"])
    buffer = io.BytesIO()
    workbook.save(buffer)

    extracted = extract_sheet(buffer.getvalue())
    chunks = chunk_blocks(
        [block.as_dict() for block in extracted.blocks],
        max_tokens=80,
        overlap_tokens=0,
        count_tokens=lambda text: max(1, len(text) // 4),
        document_name="Foodtrucks.xlsx",
    )

    assert chunks[0].text == (
        "[FILE: Foodtrucks.xlsx | SHEET: Foodtrucks | SECTION_CONTEXT:  | "
        "SPATIAL_HEADERS: {columns: (Nom, Zona)}]\n"
        "Summary: Sheet containing columns (Nom, Zona). Total rows: 1."
    )
    assert chunks[1].text == (
        "[FILE: Foodtrucks.xlsx | SHEET: Foodtrucks | SECTION_CONTEXT:  | "
        "SPATIAL_HEADERS: {Nom: Taco, Zona: Nord}]\n"
        "Nom is Taco. Zona is Nord."
    )
    assert chunks[0].text.count("[FILE:") == 1
    assert chunks[1].text.count("[FILE:") == 1


def test_header_is_found_below_a_title_on_an_offset_generic_sheet() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Full 1"
    sheet["C1"] = "Foodtrucks 2019"
    sheet["C2"] = 2019
    sheet["C3"] = "Nom"
    sheet["D3"] = "Zona"
    sheet["C4"] = "Taco"
    sheet["D4"] = "Nord"
    buffer = io.BytesIO()
    workbook.save(buffer)

    extracted = extract_sheet(buffer.getvalue(), filename="Foodtrucks 2019.xlsx")
    text = extracted.blocks[0].text

    assert "SHEET: Full 1" in text
    assert "FILE: Foodtrucks 2019.xlsx" in text
    assert "columns (Nom, Zona)" in text
    assert "Nom is Taco" in text and "Zona is Nord" in text
    assert "Columna" not in text
    assert "Foodtrucks 2019: Nom" not in text
    assert "Foodtrucks 2019: 2019" not in text
    assert "SECTION_CONTEXT: Foodtrucks 2019" in text


def test_sparse_empty_columns_do_not_invent_columna_13() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Full 1"
    sheet.append(["Nom"] + [None] * 12 + ["Zona"])
    sheet.append(["Taco"] + [None] * 12 + ["Nord"])
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "Nom is Taco" in text and "Zona is Nord" in text
    assert "Columna" not in text


def test_xls_is_supported_and_uses_xlrd() -> None:
    content = (Path(__file__).parent / "fixtures" / "sample.xls").read_bytes()

    extracted = extract_sheet(content)

    assert extracted.backend == "pandas+xlrd"
    assert "Concepte is Barra" in extracted.blocks[0].text
    assert "Import is 40" in extracted.blocks[0].text


def test_quantity_matrix_keeps_the_row_and_the_column_together() -> None:
    """A label column plus a numeric grid is one fact per intersection."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Stock"
    sheet["B1"] = "Group A"
    sheet.merge_cells("B1:C1")
    sheet["D1"] = "Group B"
    sheet.merge_cells("D1:E1")
    sheet["A2"] = "Item"
    sheet["B2"] = "North"
    sheet["C2"] = "South"
    sheet["D2"] = "East"
    sheet["E2"] = "West"
    sheet["A3"] = "Widgets"
    sheet["B3"] = 2
    sheet["C3"] = 5
    sheet["D3"] = 9
    sheet["E3"] = 1
    sheet["A4"] = "Bolts"
    sheet["B4"] = 4
    sheet["C4"] = 0
    sheet["D4"] = 3
    sheet["E4"] = 8
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue(), filename="stock.xlsx").blocks[0].text

    assert "Row Widgets, column Group A > North: 2." in text
    assert "Row Widgets, column Group B > East: 9." in text
    assert "Row Bolts, column Group A > South: 0." in text
    assert "FILE: stock.xlsx" in text and "SHEET: Stock" in text


def test_calendar_matrix_binds_each_value_to_its_slot() -> None:
    """Grouped column banners plus a repeating sub-header are a matrix."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Rota"
    sheet["B1"] = "Mon"
    sheet.merge_cells("B1:C1")
    sheet["D1"] = "Tue"
    sheet.merge_cells("D1:E1")
    sheet["B2"] = "AM"
    sheet["C2"] = "PM"
    sheet["D2"] = "AM"
    sheet["E2"] = "PM"
    sheet["A3"] = "Ada"
    sheet["B3"] = "In"
    sheet["C3"] = "Out"
    sheet["D3"] = "In"
    sheet["E3"] = "Out"
    sheet["A4"] = "Bea"
    sheet["B4"] = "Out"
    sheet["C4"] = "In"
    sheet["D4"] = "Out"
    sheet["E4"] = "In"
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert any(
        "Ada" in fact and "Mon > PM is Out" in fact for fact in text.split("\n\n")
    )
    assert any(
        "Bea" in fact and "Tue > AM is Out" in fact for fact in text.split("\n\n")
    )


def test_side_by_side_lists_stay_one_chunk_per_column() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Crews"
    sheet["A1"] = "CREWS ALPHA"
    sheet["A2"] = "Long crew name alpha"
    sheet["B2"] = "Long crew name beta"
    sheet["C2"] = "Long crew name gamma"
    sheet["A3"] = "ann"
    sheet["B3"] = "bob"
    sheet["C3"] = "cara"
    sheet["A4"] = "dee"
    sheet["C4"] = "eve"
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "SECTION_CONTEXT: CREWS ALPHA" in text
    assert "Column Long crew name alpha contains: ann, dee." in text
    assert "Column Long crew name beta contains: bob." in text
    assert "Column Long crew name gamma contains: cara, eve." in text


def test_vertical_merge_is_the_parent_of_each_child_row() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tasks"
    sheet["A1"] = "Area"
    sheet["B1"] = "Task"
    sheet["C1"] = "Owner"
    sheet["A2"] = "North"
    sheet.merge_cells("A2:A3")
    sheet["B2"] = "Build"
    sheet["C2"] = "Ana"
    sheet["B3"] = "Paint"
    sheet["C3"] = "Bea"
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "SECTION_CONTEXT: Area: North" in text
    assert "Task is Build" in text and "Owner is Ana" in text
    assert "Task is Paint" in text and "Owner is Bea" in text
    assert text.count("Area: North") >= 2



def test_calendar_matrix_keeps_day_and_slot_on_each_cell() -> None:
    """Grouped column banners plus a repeating subheader are a matrix."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Week"
    sheet["B1"] = "Mon"
    sheet.merge_cells("B1:C1")
    sheet["D1"] = "Tue"
    sheet.merge_cells("D1:E1")
    sheet["A2"] = "Person"
    sheet["B2"] = "AM"
    sheet["C2"] = "PM"
    sheet["D2"] = "AM"
    sheet["E2"] = "PM"
    sheet["A3"] = "Alice"
    sheet["B3"] = "In"
    sheet["C3"] = "Out"
    sheet["D3"] = "In"
    sheet["E3"] = "Out"
    sheet["A4"] = "Bob"
    sheet["B4"] = "Out"
    sheet["C4"] = "In"
    sheet["D4"] = "Out"
    sheet["E4"] = "In"
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue(), filename="rota.xlsx").blocks[0].text

    assert any(
        "Alice" in fact and "Mon > PM is Out" in fact for fact in text.split("\n\n")
    )
    assert any(
        "Bob" in fact and "Tue > AM is Out" in fact for fact in text.split("\n\n")
    )
    assert "FILE: rota.xlsx" in text and "SHEET: Week" in text


def test_quantity_matrix_binds_each_number_to_its_column_group() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Stock"
    sheet["B1"] = "North"
    sheet.merge_cells("B1:C1")
    sheet["A2"] = "Item"
    sheet["B2"] = "Shelf"
    sheet["C2"] = "Back"
    sheet["A3"] = "Bolts"
    sheet["B3"] = 4
    sheet["C3"] = 9
    sheet["A4"] = "Nuts"
    sheet["B4"] = 1
    sheet["C4"] = 2
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "Row Bolts, column North > Shelf: 4." in text
    assert "Row Nuts, column North > Back: 2." in text
    assert "Bolts is 4" not in text


def test_side_by_side_lists_stay_one_fact_per_column() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Crews"
    sheet["A1"] = "CREWS SATURDAY"
    sheet["A2"] = "Alpha lead - north yard"
    sheet["B2"] = "Beta lead - south yard"
    sheet["C2"] = "Gamma lead - gate"
    sheet["A3"] = "ann"
    sheet["B3"] = "beau"
    sheet["C3"] = "cio"
    sheet["A4"] = "dee"
    sheet["C4"] = "fay"
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "SECTION_CONTEXT: CREWS SATURDAY" in text
    assert "Column Alpha lead - north yard contains: ann, dee." in text
    assert "Column Gamma lead - gate contains: cio, fay." in text
    assert "ann is beau" not in text


def test_vertical_merge_becomes_section_context_for_each_child_row() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Jobs"
    sheet["A1"] = "Area"
    sheet["B1"] = "Task"
    sheet["C1"] = "Owner"
    sheet["A2"] = "Stage"
    sheet.merge_cells("A2:A3")
    sheet["B2"] = "Raise wall"
    sheet["C2"] = "Ada"
    sheet["B3"] = "Hang lights"
    sheet["C3"] = "Ben"
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = extract_sheet(buffer.getvalue()).blocks[0].text

    assert "SECTION_CONTEXT: Area: Stage" in text
    assert "Task is Raise wall" in text and "Owner is Ada" in text
    assert "Task is Hang lights" in text and "Owner is Ben" in text
    assert text.count("Area: Stage") >= 2


def test_zone_facts_and_total_columns_stay_separate_chunks() -> None:
    """Each zone intersection and each total column is its own retrievable fact.

    The chunker must not glue a zone quantity to the sheet total, and must not
    split a fact's metadata line away from the sentence that states the number.
    """
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Stock"
    sheet["B1"] = "Group A"
    sheet.merge_cells("B1:C1")
    sheet["A2"] = "Item"
    sheet["B2"] = "North"
    sheet["C2"] = "South"
    sheet["D2"] = "Needed"
    sheet["E2"] = "On hand"
    sheet["A3"] = "Widgets"
    sheet["B3"] = 26
    sheet["C3"] = 24
    sheet["D3"] = 136
    sheet["E3"] = 160
    sheet["A4"] = "Bolts"
    sheet["B4"] = 5
    sheet["C4"] = 12
    sheet["D4"] = 40
    sheet["E4"] = 50
    buffer = io.BytesIO()
    workbook.save(buffer)

    extracted = extract_sheet(buffer.getvalue(), filename="stock.xlsx")
    chunks = chunk_blocks(
        [block.as_dict() for block in extracted.blocks],
        max_tokens=200,
        overlap_tokens=0,
        count_tokens=lambda text: max(1, len(text) // 4),
        document_name="stock.xlsx",
    )
    bodies = [chunk.text for chunk in chunks]

    def one(needle: str) -> str:
        matches = [body for body in bodies if needle in body]
        assert len(matches) == 1, needle
        return matches[0]

    north = one("column Group A > North: 26.")
    south = one("column Group A > South: 24.")
    needed = one("column Needed: 136.")
    on_hand = one("column On hand: 160.")

    for fact in (north, south, needed, on_hand):
        assert fact.startswith("[FILE: stock.xlsx | SHEET: Stock |")
        assert fact.count("[FILE:") == 1
        assert "Widgets" in fact
    assert len({north, south, needed, on_hand}) == 4
    assert "136" not in north
    assert "160" not in north
    assert "26" not in needed
