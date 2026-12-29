"""Extraction and traceability tests that need no network access.

These lock down the properties the citation layer depends on: a Google Doc must
arrive as DOCX, headings must survive the export, and every block must carry a
locator.
"""

from __future__ import annotations

import io
from pathlib import Path

from docx import Document

from ingestion.extraction import extract, is_supported
from ingestion.extraction.plain_text import extract as extract_text
from ingestion.gdrive.models import DownloadedFile, DriveFile
from ingestion.records import build_record

FIXTURES = Path(__file__).parent / "fixtures"


def drive_file(**overrides) -> DriveFile:
    defaults = {
        "id": "1AbCdEf",
        "name": "Acta Assemblea 2026-03",
        "mime_type": "application/vnd.google-apps.document",
        "web_view_link": "https://docs.google.com/document/d/1AbCdEf/edit",
        "created_time": "2026-03-01T10:00:00.000Z",
        "modified_time": "2026-03-02T11:30:00.000Z",
        "size_bytes": 4096,
        "md5_checksum": None,
        "parent_id": "parent-1",
        "breadcrumbs": ("marti", "actes"),
    }
    defaults.update(overrides)
    return DriveFile(**defaults)


def docx_bytes() -> bytes:
    document = Document()
    document.add_heading("Punt 1. Pressupost", level=1)
    document.add_paragraph("S'aprova el pressupost anual de la barra.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def downloaded(content: bytes, media_type: str, name: str) -> DownloadedFile:
    return DownloadedFile(
        file=drive_file(name=name, mime_type=media_type),
        content=content,
        effective_mime_type=media_type,
        export_mime_type=None,
        sha256="c" * 64,
    )


def fixture(name: str, media_type: str) -> DownloadedFile:
    return downloaded((FIXTURES / name).read_bytes(), media_type, name)


def test_google_doc_exports_as_docx() -> None:
    source = drive_file()
    assert source.export_mime_type == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert source.folder_path == "marti/actes"


def test_source_uri_falls_back_when_link_missing() -> None:
    source = drive_file(web_view_link=None)
    assert source.source_uri == "https://drive.google.com/file/d/1AbCdEf/view"


def test_exported_filename_gains_extension() -> None:
    downloaded = DownloadedFile(
        file=drive_file(),
        content=b"",
        effective_mime_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        export_mime_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        sha256="0" * 64,
    )
    assert downloaded.suggested_filename.endswith(".docx")


def test_docx_extraction_keeps_heading_context() -> None:
    content = docx_bytes()
    downloaded = DownloadedFile(
        file=drive_file(),
        content=content,
        effective_mime_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        export_mime_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        sha256="a" * 64,
    )

    extracted = extract(downloaded)
    body = [block for block in extracted.blocks if "pressupost anual" in block.text]

    assert body, "paragraph text was not extracted"
    assert body[0].heading == "Punt 1. Pressupost"
    assert "paragraph" in body[0].locator


def test_record_carries_full_provenance() -> None:
    downloaded = DownloadedFile(
        file=drive_file(),
        content=docx_bytes(),
        effective_mime_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        export_mime_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        sha256="b" * 64,
    )
    record = build_record(downloaded, extract(downloaded))
    source = record.source

    assert source["source_type"] == "google_drive"
    assert source["drive_file_id"] == "1AbCdEf"
    assert source["folder_path"] == "marti/actes"
    assert source["breadcrumbs"] == ["marti", "actes"]
    assert source["sha256"] == "b" * 64
    assert source["modified_time"] == "2026-03-02T11:30:00.000Z"
    assert record.extraction["block_count"] == len(record.blocks)
    assert all("locator" in block for block in record.blocks)


def test_plain_text_blocks_record_line_offsets() -> None:
    extracted = extract_text("Primer paràgraf.\n\nSegon paràgraf.".encode())
    assert [block.locator["line_start"] for block in extracted.blocks] == [1, 3]


def test_support_detection_uses_extension_fallback() -> None:
    assert is_supported("application/octet-stream", "notes.pdf")
    assert not is_supported("application/octet-stream", "archive.zip")


def test_legacy_word_and_odt_are_supported() -> None:
    """Both formats must dispatch to an extractor rather than being skipped."""
    assert is_supported("application/msword", "acta.doc")
    assert is_supported("application/vnd.oasis.opendocument.text", "acta.odt")
    assert is_supported("application/octet-stream", "acta.doc")
    assert is_supported("application/octet-stream", "acta.odt")


def test_legacy_doc_reads_text_in_document_order() -> None:
    extracted = extract(fixture("testWORD.doc", "application/msword"))
    texts = [block.text for block in extracted.blocks]

    assert extracted.backend == "olefile+piece-table"
    assert texts[0] == "Sample Word Document Title"
    assert "This is a sample Microsoft Word Document." in texts
    assert texts.index("Heading Level 1") < texts.index("Heading Level 2")


def test_legacy_doc_drops_field_instructions() -> None:
    """A hyperlink's caption is content; the `HYPERLINK` formula behind it is not."""
    extracted = extract(fixture("testWORD.doc", "application/msword"))
    body = "\n".join(block.text for block in extracted.blocks)

    assert "HYPERLINK" not in body
    assert "http://tika.apache.org/" in body
    # Field and object placeholders must not survive as one-character blocks.
    assert all(block.text.strip() for block in extracted.blocks)
    assert not any(character < " " for character in body.replace("\n", ""))


def test_doc_named_file_holding_docx_bytes_still_parses() -> None:
    """Drive folders really do contain `.docx` files renamed to `.doc`."""
    extracted = extract(downloaded(docx_bytes(), "application/msword", "acta.doc"))
    assert "mislabelled" in extracted.backend
    assert any("pressupost anual" in block.text for block in extracted.blocks)


def test_odt_keeps_heading_context_and_separates_notes() -> None:
    extracted = extract(
        fixture("testDOC.odt", "application/vnd.oasis.opendocument.text")
    )
    by_element: dict[str, list] = {}
    for block in extracted.blocks:
        by_element.setdefault(str(block.locator["element"]), []).append(block)

    assert extracted.backend == "odt-zip+elementtree"
    assert by_element["heading"][0].text == "Apache Tika Test Document"

    body = [block for block in by_element["paragraph"] if "difficult" in block.text]
    assert body, "body paragraph was not extracted"
    assert body[0].heading == "Apache Tika Test Document"
    # The footnote belongs to its own block, not spliced into the sentence.
    assert "simple footnote" not in body[0].text
    assert by_element["note"][0].text == "This is of course a simple footnote"
    assert by_element["note"][0].locator["citation"] == "1"
    assert by_element["comment"][0].locator["author"] == "Bart Hanssens"


def test_odt_ignores_deleted_revisions() -> None:
    """Text a tracked change removed is edit history, and must not be indexed."""
    extracted = extract(
        fixture("testDOC.odt", "application/vnd.oasis.opendocument.text")
    )
    assert all(block.text != "complex" for block in extracted.blocks)
