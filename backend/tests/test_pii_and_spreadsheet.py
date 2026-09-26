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


def test_xls_is_supported_and_uses_xlrd() -> None:
    content = (Path(__file__).parent / "fixtures" / "sample.xls").read_bytes()

    extracted = extract_sheet(content)

    assert extracted.backend == "pandas+xlrd"
    assert "Concepte: Barra" in extracted.blocks[0].text
    assert "Import: 40" in extracted.blocks[0].text
