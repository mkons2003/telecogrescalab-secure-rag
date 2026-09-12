"""Extraction and traceability tests that need no network access.

These lock down the properties the citation layer depends on: a Google Doc must
arrive as DOCX, headings must survive the export, and every block must carry a
locator.
"""

from __future__ import annotations

import io

from docx import Document

from ingestion.extraction import extract, is_supported
from ingestion.extraction.plain_text import extract as extract_text
from ingestion.gdrive.models import DownloadedFile, DriveFile
from ingestion.records import build_record


def drive_file(**overrides) -> DriveFile:
    defaults = dict(
        id="1AbCdEf",
        name="Acta Assemblea 2026-03",
        mime_type="application/vnd.google-apps.document",
        web_view_link="https://docs.google.com/document/d/1AbCdEf/edit",
        created_time="2026-03-01T10:00:00.000Z",
        modified_time="2026-03-02T11:30:00.000Z",
        size_bytes=4096,
        md5_checksum=None,
        parent_id="parent-1",
        breadcrumbs=("marti", "actes"),
    )
    defaults.update(overrides)
    return DriveFile(**defaults)


def docx_bytes() -> bytes:
    document = Document()
    document.add_heading("Punt 1. Pressupost", level=1)
    document.add_paragraph("S'aprova el pressupost anual de la barra.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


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
    extracted = extract_text("Primer paràgraf.\n\nSegon paràgraf.".encode("utf-8"))
    assert [block.locator["line_start"] for block in extracted.blocks] == [1, 3]


def test_support_detection_uses_extension_fallback() -> None:
    assert is_supported("application/octet-stream", "notes.pdf")
    assert not is_supported("application/octet-stream", "archive.zip")
