"""PDF text extraction (one block per page).

Page granularity is deliberate: a PDF citation that cannot name the page is
close to useless for someone verifying a claim against the original minutes.
"""

from __future__ import annotations

import io
import logging

import pdfplumber

from ingestion.extraction.models import ExtractedDocument, TextBlock

logger = logging.getLogger(__name__)


def extract(content: bytes) -> ExtractedDocument:
    blocks: list[TextBlock] = []
    warnings: list[str] = []

    try:
        pdf = pdfplumber.open(io.BytesIO(content))
    except Exception as exc:  # noqa: BLE001 - corrupt or mislabeled PDF bytes
        # Corrupt or non-PDF bytes labeled as application/pdf.
        logger.warning("Cannot open PDF: %s", exc)
        return ExtractedDocument(
            blocks=(),
            backend="pdfplumber",
            warnings=(f"unreadable PDF: {exc}",),
        )

    with pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception as exc:  # noqa: BLE001 - skip unreadable pages
                warnings.append(f"page {page_number}: {exc}")
                continue

            text = text.strip()
            if not text:
                # Usually a scanned page. Flagged rather than dropped silently,
                # since it signals that OCR is needed for this document.
                warnings.append(f"page {page_number}: no extractable text")
                continue

            blocks.append(
                TextBlock(
                    order=len(blocks),
                    text=text,
                    locator={"page": page_number},
                )
            )

    return ExtractedDocument(
        blocks=tuple(blocks), backend="pdfplumber", warnings=tuple(warnings)
    )
