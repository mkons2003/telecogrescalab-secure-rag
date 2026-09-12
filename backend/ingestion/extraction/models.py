"""Extraction records.

Text is extracted as *blocks*, never as one flat string. A block carries a
`locator` describing exactly where it came from inside the file (PDF page,
DOCX paragraph, spreadsheet sheet) and the `heading` in force at that point.

That is what makes end-to-end traceability possible: when a chunk is later
built from one or more blocks, the citation can name the file, the folder path,
the Drive URL *and* the page or section, instead of only the document.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class TextBlock:
    """One addressable unit of extracted text."""

    order: int
    text: str
    locator: dict[str, Any] = field(default_factory=dict)
    heading: str | None = None

    @property
    def char_count(self) -> int:
        return len(self.text)

    def as_dict(self) -> dict[str, Any]:
        return {
            "order": self.order,
            "text": self.text,
            "char_count": self.char_count,
            "heading": self.heading,
            "locator": self.locator,
        }


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """All text recovered from a single file."""

    blocks: tuple[TextBlock, ...]
    backend: str
    warnings: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return "\n\n".join(block.text for block in self.blocks)

    @property
    def char_count(self) -> int:
        return sum(block.char_count for block in self.blocks)


class UnsupportedMediaTypeError(RuntimeError):
    """No parser is registered for this media type."""
