"""OpenDocument Text (.odt) extraction.

An ODT file is a ZIP whose `content.xml` holds the document body, so the
standard library is enough — no converter and no extra dependency. Headings
(`text:h`) are tracked the same way as in the DOCX parser, which keeps section
context consistent across formats.

The body is walked structurally rather than with a flat `iter()` over every
element, because ODF nests content in ways a flat scan gets wrong:

- A footnote and a comment live *inside* the paragraph that references them, so
  flattening splices them into the middle of a sentence. Inline text stops at
  those boundaries and they become blocks of their own.
- `text:tracked-changes` stores the text a *deleted* revision used to contain.
  That is edit history, not document content, and indexing it would let the
  assistant quote sentences the author removed. The subtree is skipped.
- Drawing shapes carry SVG alt-text (`svg:title`, `svg:desc`) alongside the
  shape's real text. Only the text is kept, as its own block.
- A comment wraps `dc:creator` and `dc:date` around its body, so a note's text
  is read from its paragraphs and the author lands in the locator instead.

Two hardening measures, because the bytes come from an external source:

- **No DTD.** A `DOCTYPE` or `ENTITY` declaration is rejected outright. Entity
  expansion ("billion laughs") is the one practical attack on `ElementTree`,
  and it is impossible without a DTD, so refusing one removes the class of bug
  rather than mitigating it.
- **Bounded decompression.** The declared uncompressed size is checked before
  reading, so a zip bomb cannot exhaust memory.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterable
from xml.etree import ElementTree

from ingestion.extraction.models import ExtractedDocument, TextBlock

TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
TABLE_NS = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
OFFICE_NS = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
DRAWING_NS = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
DC_NS = "http://purl.org/dc/elements/1.1/"

MAX_CONTENT_BYTES = 64 * 1024 * 1024


def _text(tag: str) -> str:
    return f"{{{TEXT_NS}}}{tag}"


def _table(tag: str) -> str:
    return f"{{{TABLE_NS}}}{tag}"


def _office(tag: str) -> str:
    return f"{{{OFFICE_NS}}}{tag}"


BODY_TEXT = _office("text")
ANNOTATION = _office("annotation")

HEADING = _text("h")
PARAGRAPH = _text("p")
NOTE = _text("note")
NOTE_BODY = _text("note-body")
NOTE_CITATION = _text("note-citation")
NOTE_CLASS = _text("note-class")
TRACKED_CHANGES = _text("tracked-changes")
SPACES = _text("s")
TAB = _text("tab")
LINE_BREAK = _text("line-break")
OUTLINE_LEVEL = _text("outline-level")
SPACE_COUNT = _text("c")

TABLE = _table("table")
TABLE_ROW = _table("table-row")
TABLE_CELL = _table("table-cell")
TABLE_NAME = _table("name")

DRAWING_PREFIX = f"{{{DRAWING_NS}}}"
DRAWING_NAME = f"{DRAWING_PREFIX}name"
DC_CREATOR = f"{{{DC_NS}}}creator"
DC_DATE = f"{{{DC_NS}}}date"

# Subtrees whose text must not be spliced into the paragraph containing them,
# but which do carry content worth keeping as a block of its own.
INLINE_STOP = frozenset({NOTE, ANNOTATION})

# Subtrees dropped outright: revision history is not document content.
SKIPPED = frozenset({TRACKED_CHANGES})


def _is_drawing(tag: str) -> bool:
    return tag.startswith(DRAWING_PREFIX)


class MalformedDocumentError(RuntimeError):
    """The file is not a readable ODT package."""


def extract(content: bytes) -> ExtractedDocument:
    xml_bytes = _read_content_xml(content)
    _reject_dtd(xml_bytes)

    root = ElementTree.fromstring(xml_bytes)
    body = root.find(f".//{BODY_TEXT}")
    collector = _Collector()
    collector.walk(body if body is not None else root)

    return ExtractedDocument(
        blocks=tuple(collector.blocks), backend="odt-zip+elementtree"
    )


class _Collector:
    """Builds blocks while remembering the heading currently in force."""

    def __init__(self) -> None:
        self.blocks: list[TextBlock] = []
        self._heading: str | None = None
        self._table_index = 0

    def walk(self, element: ElementTree.Element) -> None:
        for child in element:
            tag = child.tag
            if tag in SKIPPED:
                continue
            if tag == HEADING:
                self._add_heading(child)
            elif tag == PARAGRAPH:
                self._add_paragraph(child)
            elif tag == TABLE:
                self._add_table(child)
            elif tag in INLINE_STOP:
                self._add_note(child)
            elif _is_drawing(tag):
                self._add_drawing(child)
            else:
                # Lists, sections, and indexes are containers; their paragraphs
                # are the content, so keep descending.
                self.walk(child)

    def _add_heading(self, element: ElementTree.Element) -> None:
        text = _inline_text(element)
        if text:
            self._heading = text
            self._emit(
                text,
                {
                    "element": "heading",
                    "level": element.get(OUTLINE_LEVEL),
                },
            )
        self._collect_nested(element)

    def _add_paragraph(self, element: ElementTree.Element) -> None:
        text = _inline_text(element)
        if text:
            self._emit(text, {"element": "paragraph"})
        self._collect_nested(element)

    def _add_table(self, element: ElementTree.Element) -> None:
        rows: list[str] = []
        for row in element.iter(TABLE_ROW):
            cells = [_inline_text(cell) for cell in row.iter(TABLE_CELL)]
            rendered = " | ".join(cell for cell in cells if cell)
            if rendered:
                rows.append(rendered)
        if rows:
            self._emit(
                "\n".join(rows),
                {
                    "element": "table",
                    "table": self._table_index,
                    "name": element.get(TABLE_NAME),
                },
            )
            self._table_index += 1
        self._collect_nested(element)

    def _add_note(self, element: ElementTree.Element) -> None:
        body = element.find(NOTE_BODY)
        scope = body if body is not None else element
        # Read the paragraphs rather than the whole subtree: a comment wraps its
        # body in `dc:creator` and `dc:date`, which are attribution, not text.
        text = _join(_inline_text(node) for node in scope.iter(PARAGRAPH))
        if not text:
            return

        if element.tag == ANNOTATION:
            author = element.find(DC_CREATOR)
            date = element.find(DC_DATE)
            locator: dict[str, object] = {
                "element": "comment",
                "author": author.text if author is not None else None,
                "date": date.text if date is not None else None,
            }
        else:
            citation = element.find(NOTE_CITATION)
            locator = {
                "element": "note",
                "note_class": element.get(NOTE_CLASS),
                "citation": citation.text if citation is not None else None,
            }
        self._emit(text, locator)

    def _add_drawing(self, element: ElementTree.Element) -> None:
        """Emit the text inside a shape, frame, or text box."""
        text = _join(_inline_text(node) for node in element.iter(PARAGRAPH))
        if text:
            self._emit(
                text,
                {"element": "drawing", "name": element.get(DRAWING_NAME)},
            )

    def _collect_nested(self, element: ElementTree.Element) -> None:
        """Emit the notes and shapes that `_inline_text` deliberately skipped.

        This mirrors that traversal's stopping rules, so each nested subtree is
        reached exactly once and never from inside another one.
        """
        for child in element:
            if child.tag in SKIPPED:
                continue
            if child.tag in INLINE_STOP:
                self._add_note(child)
            elif _is_drawing(child.tag):
                self._add_drawing(child)
            else:
                self._collect_nested(child)

    def _emit(self, text: str, locator: dict[str, object]) -> None:
        locator["index"] = len(self.blocks)
        self.blocks.append(
            TextBlock(
                order=len(self.blocks),
                text=text,
                locator=locator,
                heading=self._heading,
            )
        )


def _join(texts: Iterable[str]) -> str:
    return "\n".join(text for text in texts if text)


def _inline_text(element: ElementTree.Element) -> str:
    """Flatten inline content, stopping at notes, comments, and shapes."""
    parts: list[str] = []

    def visit(node: ElementTree.Element) -> None:
        if node.text:
            parts.append(node.text)
        for child in node:
            if child.tag in SKIPPED:
                continue
            if child.tag in INLINE_STOP or _is_drawing(child.tag):
                # The subtree's text becomes its own block, but the tail after
                # it continues the sentence this paragraph is building.
                if child.tail:
                    parts.append(child.tail)
                continue
            if child.tag == TAB:
                parts.append("\t")
            elif child.tag == LINE_BREAK:
                parts.append("\n")
            elif child.tag == SPACES:
                parts.append(" " * max(1, int(child.get(SPACE_COUNT) or 1)))
            else:
                visit(child)
            if child.tail:
                parts.append(child.tail)

    visit(element)
    return "".join(parts).strip()


def _read_content_xml(content: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            info = archive.getinfo("content.xml")
            if info.file_size > MAX_CONTENT_BYTES:
                raise MalformedDocumentError(
                    f"content.xml declares {info.file_size} bytes, above the "
                    f"{MAX_CONTENT_BYTES}-byte limit"
                )
            return archive.read("content.xml")
    except KeyError as exc:
        raise MalformedDocumentError(
            "Not an ODT package: no content.xml inside the archive"
        ) from exc
    except zipfile.BadZipFile as exc:
        raise MalformedDocumentError(f"Not a readable ODT package: {exc}") from exc


def _reject_dtd(xml_bytes: bytes) -> None:
    prologue = xml_bytes[:4096].lower()
    if b"<!doctype" in prologue or b"<!entity" in prologue:
        raise MalformedDocumentError(
            "content.xml declares a DTD, which ODT does not need and which "
            "enables entity-expansion attacks; refusing to parse it"
        )
