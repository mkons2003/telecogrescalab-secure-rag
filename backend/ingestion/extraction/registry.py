"""Media-type dispatch for extraction.

Dispatch is on the *effective* media type — the format the bytes actually
arrived in after any Google export — not on the Drive media type. A Google Doc
reaches this table as DOCX, never as `application/vnd.google-apps.document`.
"""

from __future__ import annotations

from collections.abc import Callable

from ingestion.cleaners.pii import sanitize_document
from ingestion.extraction import (
    docx,
    html_text,
    legacy_doc,
    odt,
    pdf,
    plain_text,
    spreadsheet,
)
from ingestion.extraction.models import ExtractedDocument, UnsupportedMediaTypeError
from ingestion.gdrive.models import DownloadedFile

Extractor = Callable[[bytes], ExtractedDocument]

EXTRACTORS: dict[str, Extractor] = {
    "application/pdf": pdf.extract,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (
        docx.extract
    ),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (
        spreadsheet.extract
    ),
    # Legacy BIFF workbooks. Same extractor; it picks xlrd from the OLE header.
    "application/vnd.ms-excel": spreadsheet.extract,
    # Legacy Word. Drive also reports the two older aliases for files uploaded
    # by some clients, and all three are the same OLE2 container.
    "application/msword": legacy_doc.extract,
    "application/vnd.ms-word": legacy_doc.extract,
    "application/doc": legacy_doc.extract,
    "application/rtf": legacy_doc.extract,
    "text/rtf": legacy_doc.extract,
    "application/vnd.oasis.opendocument.text": odt.extract,
    "text/plain": plain_text.extract,
    "text/markdown": plain_text.extract,
    "text/csv": plain_text.extract,
    "text/html": html_text.extract,
    "application/xhtml+xml": html_text.extract,
}

# Fallback when Drive reports a generic media type (common for files uploaded
# from a phone) but the extension is unambiguous.
EXTENSION_FALLBACKS: dict[str, Extractor] = {
    ".pdf": pdf.extract,
    ".docx": docx.extract,
    ".doc": legacy_doc.extract,
    ".odt": odt.extract,
    ".rtf": legacy_doc.extract,
    ".xlsx": spreadsheet.extract,
    ".xls": spreadsheet.extract,
    ".txt": plain_text.extract,
    ".md": plain_text.extract,
    ".csv": plain_text.extract,
    ".html": html_text.extract,
    ".htm": html_text.extract,
}

SUPPORTED_MEDIA_TYPES: frozenset[str] = frozenset(EXTRACTORS)


def extract(downloaded: DownloadedFile) -> ExtractedDocument:
    """Extract text from downloaded bytes, or say why it cannot be done."""
    extractor = EXTRACTORS.get(downloaded.effective_mime_type)

    if extractor is None:
        name = downloaded.suggested_filename.lower()
        for extension, candidate in EXTENSION_FALLBACKS.items():
            if name.endswith(extension):
                extractor = candidate
                break

    if extractor is None:
        raise UnsupportedMediaTypeError(
            f"No extractor for {downloaded.effective_mime_type!r} "
            f"({downloaded.suggested_filename})"
        )

    # Redact before the record is written. Chunking sanitizes again so a
    # previously extracted artifact cannot reach the embedder with a DNI.
    # Spreadsheet lines name the file here; other extractors gain that prefix
    # later, when the loader chunks them.
    if extractor is spreadsheet.extract:
        document = spreadsheet.extract(
            downloaded.content, filename=downloaded.file.name
        )
    else:
        document = extractor(downloaded.content)
    return sanitize_document(document)


def is_supported(media_type: str, filename: str) -> bool:
    if media_type in EXTRACTORS:
        return True
    lowered = filename.lower()
    return any(lowered.endswith(ext) for ext in EXTENSION_FALLBACKS)
