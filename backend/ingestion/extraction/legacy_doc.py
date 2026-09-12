"""Legacy Word 97-2003 (.doc) extraction.

`.doc` is not a zipped format, so `python-docx` cannot read it: it is an OLE2
compound file whose text lives in the `WordDocument` stream, split into pieces
described by a *piece table* in the companion `0Table`/`1Table` stream. Each
piece is either CP-1252 (one byte per character) or UTF-16LE, and the pieces are
not necessarily stored in reading order.

Following the piece table is what separates readable output from a binary
scrape. A naive "pull the printable bytes out of the stream" approach yields
deleted text, field codes, and fragments in the wrong order — noise that would
be embedded and then retrieved as if it were meeting content.

Two lighter cases are handled first, because both are common in real Drive
folders: a file named `.doc` that is actually a modern `.docx`, and one that is
actually RTF. Both are detected from their magic bytes rather than their name.

Reference: [MS-DOC], sections on the FIB and the CLX/PlcPcd structures.
"""

from __future__ import annotations

import io
import logging

import olefile

from ingestion.extraction.models import ExtractedDocument, TextBlock

logger = logging.getLogger(__name__)

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGIC = b"PK\x03\x04"
RTF_MAGIC = b"{\\rt"

# Offsets inside the FIB (WordDocument stream) for Word 97 and later.
FIB_FLAGS_OFFSET = 0x000A
FIB_WHICH_TABLE_FLAG = 0x0200
FIB_FC_CLX_OFFSET = 0x01A2
FIB_LCB_CLX_OFFSET = 0x01A6

PIECE_DESCRIPTOR_SIZE = 8
CLX_PRC = 0x01
CLX_PCDT = 0x02

# Field boundaries: `0x13 instruction [0x14 result] 0x15`.
FIELD_BEGIN = "\x13"
FIELD_SEPARATOR = "\x14"
FIELD_END = "\x15"

# CR ends a paragraph; BEL ends a table cell; VT and FF are line and page breaks.
PARAGRAPH_BREAKS = "\r\x0b\x0c\x07"


class MalformedDocumentError(RuntimeError):
    """The file is not a readable legacy Word document."""


def extract(content: bytes) -> ExtractedDocument:
    """Extract text from a `.doc`, or from what the bytes really are."""
    if content.startswith(ZIP_MAGIC):
        from ingestion.extraction import docx

        logger.info("File named .doc is actually OOXML; parsing as .docx.")
        extracted = docx.extract(content)
        return ExtractedDocument(
            blocks=extracted.blocks,
            backend="python-docx (mislabelled .doc)",
            warnings=extracted.warnings,
        )

    if content[:4] == RTF_MAGIC:
        logger.info("File named .doc is actually RTF; parsing as RTF.")
        return _extract_rtf(content)

    if not content.startswith(OLE2_MAGIC):
        raise MalformedDocumentError(
            "Not a legacy Word document: no OLE2, ZIP, or RTF signature"
        )

    return _extract_ole2(content)


def _extract_ole2(content: bytes) -> ExtractedDocument:
    if not olefile.isOleFile(io.BytesIO(content)):
        raise MalformedDocumentError("OLE2 signature present but container is invalid")

    with olefile.OleFileIO(io.BytesIO(content)) as ole:
        if not ole.exists("WordDocument"):
            raise MalformedDocumentError(
                "OLE2 container has no WordDocument stream; it may be an Excel "
                "or PowerPoint file with a .doc name"
            )

        word_stream = ole.openstream("WordDocument").read()
        table_name = _table_stream_name(word_stream)
        if not ole.exists(table_name):
            raise MalformedDocumentError(f"Missing {table_name} stream")
        table_stream = ole.openstream(table_name).read()

    text = _text_from_pieces(word_stream, table_stream)
    return _blocks_from_text(text, backend="olefile+piece-table")


def _table_stream_name(word_stream: bytes) -> str:
    """Which table stream this document uses, per the FIB's fWhichTblStm bit."""
    flags = int.from_bytes(
        word_stream[FIB_FLAGS_OFFSET : FIB_FLAGS_OFFSET + 2], "little"
    )
    return "1Table" if flags & FIB_WHICH_TABLE_FLAG else "0Table"


def _text_from_pieces(word_stream: bytes, table_stream: bytes) -> str:
    """Walk the piece table and concatenate pieces in document order."""
    fc_clx = int.from_bytes(
        word_stream[FIB_FC_CLX_OFFSET : FIB_FC_CLX_OFFSET + 4], "little"
    )
    lcb_clx = int.from_bytes(
        word_stream[FIB_LCB_CLX_OFFSET : FIB_LCB_CLX_OFFSET + 4], "little"
    )
    if lcb_clx == 0 or fc_clx + lcb_clx > len(table_stream):
        raise MalformedDocumentError("Piece table (CLX) is missing or out of range")

    clx = table_stream[fc_clx : fc_clx + lcb_clx]
    plc_pcd = _find_plc_pcd(clx)

    piece_count = (len(plc_pcd) - 4) // (4 + PIECE_DESCRIPTOR_SIZE)
    if piece_count <= 0:
        raise MalformedDocumentError("Piece table declares no text pieces")

    character_positions = [
        int.from_bytes(plc_pcd[index * 4 : index * 4 + 4], "little")
        for index in range(piece_count + 1)
    ]
    descriptors_at = (piece_count + 1) * 4

    parts: list[str] = []
    for index in range(piece_count):
        start = descriptors_at + index * PIECE_DESCRIPTOR_SIZE
        descriptor = plc_pcd[start : start + PIECE_DESCRIPTOR_SIZE]
        fc_value = int.from_bytes(descriptor[2:6], "little")

        # Bit 30 set means the piece is CP-1252, and the offset is doubled.
        is_compressed = bool(fc_value & 0x40000000)
        offset = fc_value & 0x3FFFFFFF
        length = character_positions[index + 1] - character_positions[index]
        if length <= 0:
            continue

        if is_compressed:
            offset //= 2
            raw = word_stream[offset : offset + length]
            parts.append(raw.decode("cp1252", errors="replace"))
        else:
            raw = word_stream[offset : offset + length * 2]
            parts.append(raw.decode("utf-16-le", errors="replace"))

    return "".join(parts)


def _find_plc_pcd(clx: bytes) -> bytes:
    """Skip any Prc entries and return the PlcPcd payload."""
    position = 0
    while position < len(clx):
        marker = clx[position]
        if marker == CLX_PRC:
            size = int.from_bytes(clx[position + 1 : position + 3], "little")
            position += 3 + size
        elif marker == CLX_PCDT:
            size = int.from_bytes(clx[position + 1 : position + 5], "little")
            return clx[position + 5 : position + 5 + size]
        else:
            break
    raise MalformedDocumentError("Piece table contains no Pcdt record")


def _strip_field_instructions(text: str) -> str:
    """Keep the result a field displayed, drop the formula that produced it.

    A hyperlink is stored as `HYPERLINK "http://..."` followed by the caption the
    reader actually sees. Indexing the instruction would put markup into the
    index and repeat every URL twice. Fields nest, so the state is a stack: one
    entry per open field, true while that field's instruction is still running.
    """
    out: list[str] = []
    in_instruction: list[bool] = []

    for character in text:
        if character == FIELD_BEGIN:
            in_instruction.append(True)
        elif character == FIELD_SEPARATOR:
            if in_instruction:
                in_instruction[-1] = False
        elif character == FIELD_END:
            if in_instruction:
                in_instruction.pop()
        elif not any(in_instruction):
            out.append(character)

    return "".join(out)


def _blocks_from_text(text: str, *, backend: str) -> ExtractedDocument:
    """Turn a flat character stream into paragraph blocks.

    The remaining control characters are placeholders — embedded objects,
    footnote anchors, drawing anchors — and are dropped rather than emitted as
    one-character paragraphs.
    """
    cleaned = "".join(
        "\n" if character in PARAGRAPH_BREAKS else character
        for character in _strip_field_instructions(text)
        if character >= " " or character in PARAGRAPH_BREAKS or character == "\t"
    )

    blocks: list[TextBlock] = []
    for index, raw_paragraph in enumerate(cleaned.split("\n")):
        paragraph = raw_paragraph.strip()
        if not paragraph:
            continue
        blocks.append(
            TextBlock(
                order=len(blocks),
                text=paragraph,
                locator={"paragraph": index},
            )
        )

    warnings: tuple[str, ...] = ()
    if not blocks:
        warnings = ("no extractable text; the document may be empty or scanned",)

    return ExtractedDocument(blocks=tuple(blocks), backend=backend, warnings=warnings)


def _extract_rtf(content: bytes) -> ExtractedDocument:
    """Minimal RTF text recovery: drop control words and groups."""
    text = content.decode("cp1252", errors="replace")
    out: list[str] = []
    depth_skip = 0
    index = 0

    while index < len(text):
        character = text[index]
        if character == "\\":
            index += 1
            if index >= len(text):
                break
            if text[index] == "'" and index + 2 < len(text):
                try:
                    out.append(
                        bytes([int(text[index + 1 : index + 3], 16)]).decode("cp1252")
                    )
                except ValueError:
                    pass
                index += 3
                continue
            word = ""
            while index < len(text) and text[index].isalpha():
                word += text[index]
                index += 1
            while index < len(text) and (text[index].isdigit() or text[index] == "-"):
                index += 1
            if index < len(text) and text[index] == " ":
                index += 1
            if word == "par":
                out.append("\n")
            elif word == "tab":
                out.append("\t")
            elif word in {"fonttbl", "colortbl", "stylesheet", "info", "pict"}:
                depth_skip += 1
            continue
        if character == "{":
            index += 1
            continue
        if character == "}":
            depth_skip = max(0, depth_skip - 1)
            index += 1
            continue
        if depth_skip == 0:
            out.append(character)
        index += 1

    return _blocks_from_text("".join(out), backend="rtf-strip")
