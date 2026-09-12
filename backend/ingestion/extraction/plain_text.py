"""Plain-text and Markdown extraction.

Encoding is detected rather than assumed: association documents mix UTF-8 with
Windows-1252, and a wrong guess silently mangles accented Catalan text
("Assemblea" surviving but "pressupost anual" losing its accents).
"""

from __future__ import annotations

import chardet

from ingestion.extraction.models import ExtractedDocument, TextBlock

MIN_CONFIDENCE = 0.5


def extract(content: bytes) -> ExtractedDocument:
    text, warnings = _decode(content)

    blocks: list[TextBlock] = []
    line_number = 1
    for raw_paragraph in text.split("\n\n"):
        paragraph = raw_paragraph.strip()
        line_count = raw_paragraph.count("\n") + 1
        if paragraph:
            blocks.append(
                TextBlock(
                    order=len(blocks),
                    text=paragraph,
                    locator={"line_start": line_number},
                )
            )
        line_number += line_count + 1

    return ExtractedDocument(
        blocks=tuple(blocks), backend="chardet+str", warnings=tuple(warnings)
    )


def _decode(content: bytes) -> tuple[str, list[str]]:
    detection = chardet.detect(content)
    encoding = detection.get("encoding") or "utf-8"
    confidence = detection.get("confidence") or 0.0

    warnings: list[str] = []
    if confidence < MIN_CONFIDENCE:
        warnings.append(
            f"low encoding confidence ({confidence:.2f} for {encoding}); "
            "decoded with replacement characters"
        )

    return content.decode(encoding, errors="replace"), warnings
