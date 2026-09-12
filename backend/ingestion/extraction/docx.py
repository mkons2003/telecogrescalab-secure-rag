"""DOCX extraction, including Google Docs exported as DOCX.

Google Docs are exported to DOCX rather than plain text so that heading styles
survive. Headings are what give a chunk its section context
(`document_chunks.section_heading`), which matters for minutes organised as
"Punt 1. Pressupost", "Punt 2. Barra", and so on.
"""

from __future__ import annotations

import io

from docx import Document

from ingestion.extraction.models import ExtractedDocument, TextBlock


def extract(content: bytes) -> ExtractedDocument:
    document = Document(io.BytesIO(content))
    blocks: list[TextBlock] = []
    current_heading: str | None = None

    for index, paragraph in enumerate(document.paragraphs):
        text = paragraph.text.strip()
        if not text:
            continue

        style_name = (paragraph.style.name or "") if paragraph.style else ""
        if style_name.startswith(("Heading", "Title")):
            current_heading = text

        blocks.append(
            TextBlock(
                order=len(blocks),
                text=text,
                locator={"paragraph": index, "style": style_name or None},
                heading=current_heading,
            )
        )

    for table_index, table in enumerate(document.tables):
        rows = [
            " | ".join(cell.text.strip() for cell in row.cells) for row in table.rows
        ]
        rendered = "\n".join(row for row in rows if row.strip(" |"))
        if not rendered:
            continue
        blocks.append(
            TextBlock(
                order=len(blocks),
                text=rendered,
                locator={"table": table_index, "rows": len(table.rows)},
                heading=current_heading,
            )
        )

    return ExtractedDocument(blocks=tuple(blocks), backend="python-docx")
