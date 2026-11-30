"""Redact Spanish national ID numbers before any text is indexed.

DNI and NIE values show up in membership lists, budgets, and minutes. Once
they are embedded they are recoverable by similarity search, so the placeholder
has to replace them in the extracted text, before chunking.

Only candidates whose control letter matches the official modulus-23 check are
replaced. An 8-digit budget figure followed by a random letter would otherwise
be wiped, and a real identifier with a wrong letter is not a valid DNI.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ingestion.extraction.models import ExtractedDocument, TextBlock

PLACEHOLDER = "[DNI_REDACTAT]"

# Official control-letter table. Index is `number % 23`.
_CONTROL = "TRWAGMYFPDXBNJZSQVHLCKE"
_NIE_PREFIX = {"X": "0", "Y": "1", "Z": "2"}

# A candidate is one identifier, not a substring of a longer token. Separators
# cover the forms people actually type: 12345678A, 12.345.678-A, X-1234567-B.
_CANDIDATE = re.compile(
    r"""
    (?<![A-Za-z0-9])
    (?:
        \d{8}
        | \d{2}[.\s]\d{3}[.\s]\d{3}
        | [XYZ][\s-]?\d{7}
        | [XYZ][\s-]?\d[.\s]\d{3}[.\s]\d{3}
    )
    [\s-]?
    [A-Za-z]
    (?![A-Za-z0-9])
    """,
    re.IGNORECASE | re.VERBOSE,
)


def sanitize_text(text: str) -> str:
    """Replace every valid DNI or NIE in `text` with `[DNI_REDACTAT]`."""
    if not text or PLACEHOLDER == text:
        return text
    return _CANDIDATE.sub(_replace, text)


def sanitize_document(document: ExtractedDocument) -> ExtractedDocument:
    """Return a copy whose block text and headings have been redacted."""
    # Imported here so this module can load without pulling the extractor
    # registry, which itself imports `sanitize_document`.
    from ingestion.extraction.models import ExtractedDocument, TextBlock

    return ExtractedDocument(
        blocks=tuple(_sanitize_block(block, TextBlock) for block in document.blocks),
        backend=document.backend,
        warnings=document.warnings,
    )


def _sanitize_block(block: TextBlock, text_block: type[TextBlock]) -> TextBlock:
    heading = block.heading
    return text_block(
        order=block.order,
        text=sanitize_text(block.text),
        locator=block.locator,
        heading=sanitize_text(heading) if heading else heading,
    )


def _replace(match: re.Match[str]) -> str:
    return PLACEHOLDER if _is_valid(match.group(0)) else match.group(0)


def _is_valid(raw: str) -> bool:
    """True when `raw` is a DNI or NIE with the correct control letter."""
    compact = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if re.fullmatch(r"\d{8}[A-Z]", compact):
        number = int(compact[:8])
        letter = compact[8]
    elif re.fullmatch(r"[XYZ]\d{7}[A-Z]", compact):
        number = int(_NIE_PREFIX[compact[0]] + compact[1:8])
        letter = compact[8]
    else:
        return False
    return _CONTROL[number % 23] == letter
