"""Group extracted blocks into embeddable chunks without losing their origin.

Chunking is where traceability is usually lost. The common approach — join a
document into one string and split it every N tokens — produces chunks that can
only cite the file they came from, because the page or paragraph boundaries were
dissolved before the split happened.

Here a chunk is an *ordered run of whole blocks*. The extraction layer already
labelled every block with a `locator` (PDF page, DOCX paragraph, ODT element,
spreadsheet sheet), so a chunk inherits the exact list of places its text came
from and a citation can name the section, not just the document.

Two consequences of keeping blocks whole:

- The overlap between neighbouring chunks is measured in blocks rather than
  characters. A half-sentence of overlap would belong to two locators at once,
  and there would be no honest answer to "where is this text from".
- A single block larger than the token budget is the one case that must be cut
  mid-block. Those pieces keep their parent locator plus a `part` index, so the
  citation degrades to "page 4, part 2 of 3" instead of becoming a lie.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ingestion.cleaners.pii import sanitize_text

logger = logging.getLogger(__name__)

# About 200 words. Smaller than the previous 512 so one proper name is not
# diluted inside a whole page, with a short overlap so a sentence cut by the
# boundary still appears in the next chunk.
DEFAULT_MAX_TOKENS = 256
DEFAULT_OVERLAP_TOKENS = 24

TokenCounter = Callable[[str], int]


@dataclass(frozen=True, slots=True)
class Chunk:
    """One unit of text to embed, with the blocks it was built from."""

    index: int
    text: str
    token_count: int
    heading: str | None
    locators: tuple[dict[str, Any], ...]
    block_orders: tuple[int, ...]

    @property
    def char_count(self) -> int:
        return len(self.text)


def chunk_blocks(
    blocks: Sequence[dict[str, Any]],
    *,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
    count_tokens: TokenCounter | None = None,
    document_name: str = "",
) -> tuple[Chunk, ...]:
    """Turn extraction blocks into chunks of at most `max_tokens` tokens.

    Spreadsheet blocks (a locator with `sheet`) stay one extracted fact per
    chunk. A fact may be two lines (metadata prefix, then prose). Text blocks
    are packed up to the token budget. When `document_name` is set, a chunk
    that does not already carry a file marker is prefixed with
    `[Document: …]` and, for a sheet, `[Pestanya: …]`.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if not 0 <= overlap_tokens < max_tokens:
        raise ValueError("overlap_tokens must be non-negative and below max_tokens")

    counter = count_tokens or token_counter()
    chunks: list[Chunk] = []
    pending: list[tuple[dict[str, Any], int]] = []

    for block in blocks:
        # Second choke point: artifacts extracted before redaction was added
        # still pass through here on the way to the embedder.
        block = _redacted(block)
        text = str(block.get("text") or "").strip()
        if not text:
            continue

        tokens = counter(text)

        if _is_sheet(block):
            if pending:
                chunks.append(_build(len(chunks), pending))
                pending = []
            for part in _sheet_rows(block, text, max_tokens, overlap_tokens, counter):
                chunks.append(_build(len(chunks), [part]))
            continue

        if tokens > max_tokens:
            if pending:
                chunks.append(_build(len(chunks), pending))
                pending = []
            for part in _split_oversized(
                block, text, max_tokens, overlap_tokens, counter
            ):
                chunks.append(_build(len(chunks), [part]))
            continue

        if pending and _total(pending) + tokens > max_tokens:
            chunks.append(_build(len(chunks), pending))
            pending = _overlap_tail(pending, overlap_tokens, tokens, max_tokens)

        pending.append((block, tokens))

    if pending:
        chunks.append(_build(len(chunks), pending))

    if document_name:
        chunks = [_annotate(chunk, document_name, counter) for chunk in chunks]
    return tuple(chunks)


def _redacted(block: dict[str, Any]) -> dict[str, Any]:
    """Copy a block with DNI/NIE removed from the text and the heading."""
    prepared = dict(block)
    prepared["text"] = sanitize_text(str(block.get("text") or ""))
    heading = block.get("heading")
    if isinstance(heading, str) and heading:
        prepared["heading"] = sanitize_text(heading)
    return prepared


def _is_sheet(block: dict[str, Any]) -> bool:
    locator = block.get("locator") or {}
    return isinstance(locator, dict) and bool(locator.get("sheet"))


# A new spreadsheet fact starts at a metadata prefix. The following prose
# lines belong to that fact until a blank line or the next prefix.
_RECORD_START = re.compile(r"^\[(FILE|Document|Pestanya):", re.IGNORECASE)


def _sheet_rows(
    block: dict[str, Any],
    text: str,
    max_tokens: int,
    overlap_tokens: int,
    counter: TokenCounter,
) -> list[tuple[dict[str, Any], int]]:
    """One chunk per spreadsheet fact. A fact over budget is split further."""
    rows: list[tuple[dict[str, Any], int]] = []
    for fact in _sheet_facts(text):
        if counter(fact) > max_tokens:
            rows.extend(
                _split_oversized(block, fact, max_tokens, overlap_tokens, counter)
            )
            continue
        row = dict(block)
        row["text"] = fact
        rows.append((row, counter(fact)))
    return rows


def _sheet_facts(text: str) -> list[str]:
    """Group a prefix line with the prose lines that follow it."""
    facts: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            facts.append("\n".join(current))
            current.clear()

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        if current and _RECORD_START.match(line):
            flush()
        current.append(line)
    flush()
    return facts


def _annotate(chunk: Chunk, document_name: str, counter: TokenCounter) -> Chunk:
    """Prefix the text the embedder and the sparse encoder will both see."""
    sheet = next(
        (
            str(locator["sheet"])
            for locator in chunk.locators
            if locator.get("sheet")
        ),
        "",
    )
    text = contextualize(chunk.text, document_name, sheet)
    return Chunk(
        index=chunk.index,
        text=text,
        token_count=counter(text),
        heading=chunk.heading,
        locators=chunk.locators,
        block_orders=chunk.block_orders,
    )


def contextualize(text: str, document_name: str, sheet: str = "") -> str:
    """Attach the file name once. Do not stack a second prefix.

    Spreadsheet facts already start with `[FILE: … | SHEET: …]`. When that
    file slot was left empty, the loader's document name fills it. Older
    `[Document: …]` lines and non-sheet text keep the previous marker.
    """
    body = text.strip()
    lowered = body.lower()
    if lowered.startswith("[file:"):
        if document_name and re.match(r"^\[FILE:\s*\|", body):
            body = re.sub(
                r"^\[FILE:\s*\|",
                f"[FILE: {document_name} |",
                body,
                count=1,
            )
        return body
    if lowered.startswith("[document:"):
        return body
    if sheet and lowered.startswith("[pestanya:"):
        body = body.split("]", 1)[-1].strip()
    prefix = f"[Document: {document_name}]"
    if sheet:
        prefix += f" [Pestanya: {sheet}]"
    return f"{prefix} {body}".strip()


def _total(members: Sequence[tuple[dict[str, Any], int]]) -> int:
    return sum(count for _, count in members)


def _build(index: int, members: Sequence[tuple[dict[str, Any], int]]) -> Chunk:
    blocks = [block for block, _ in members]
    return Chunk(
        index=index,
        text="\n\n".join(str(block["text"]).strip() for block in blocks),
        token_count=sum(count for _, count in members),
        # The heading in force where the chunk starts; `document_chunks`
        # stores a single section heading per chunk.
        heading=blocks[0].get("heading"),
        locators=tuple(dict(block.get("locator") or {}) for block in blocks),
        block_orders=tuple(
            int(block["order"]) for block in blocks if block.get("order") is not None
        ),
    )


def _overlap_tail(
    pending: list[tuple[dict[str, Any], int]],
    overlap_tokens: int,
    next_tokens: int,
    max_tokens: int,
) -> list[tuple[dict[str, Any], int]]:
    """Choose trailing blocks to repeat at the start of the next chunk.

    The tail never includes every block of the chunk just emitted: repeating all
    of it, then failing to fit the next block, would emit the same chunk forever.
    """
    if overlap_tokens <= 0 or len(pending) < 2:
        return []

    tail: list[tuple[dict[str, Any], int]] = []
    total = 0
    for member in reversed(pending[1:]):
        if total + member[1] > overlap_tokens:
            break
        tail.insert(0, member)
        total += member[1]

    # An overlap that leaves no room for the block we are about to add would
    # force an immediate second flush, so drop it.
    if total + next_tokens > max_tokens:
        return []
    return tail


def _split_oversized(
    block: dict[str, Any],
    text: str,
    max_tokens: int,
    overlap_tokens: int,
    counter: TokenCounter,
) -> list[tuple[dict[str, Any], int]]:
    """Cut one over-long block, preserving its locator on every piece."""
    pieces = _recursive_split(text, max_tokens, overlap_tokens, counter)
    locator = dict(block.get("locator") or {})
    parts: list[tuple[dict[str, Any], int]] = []

    for position, piece in enumerate(pieces):
        part_locator = locator | {"part": position, "part_count": len(pieces)}
        parts.append(
            (
                {
                    "order": block.get("order"),
                    "text": piece,
                    "heading": block.get("heading"),
                    "locator": part_locator,
                },
                counter(piece),
            )
        )
    return parts


def _recursive_split(
    text: str, max_tokens: int, overlap_tokens: int, counter: TokenCounter
) -> list[str]:
    """Split on the largest natural boundary that fits the budget."""
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter
    except ImportError:  # pragma: no cover - dependency is declared
        return _hard_split(text, max_tokens, counter)

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_tokens,
        chunk_overlap=overlap_tokens,
        length_function=counter,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    pieces = [piece.strip() for piece in splitter.split_text(text) if piece.strip()]
    return pieces or _hard_split(text, max_tokens, counter)


def _hard_split(text: str, max_tokens: int, counter: TokenCounter) -> list[str]:
    """Last resort: cut on a character estimate of the token budget."""
    ratio = max(1, len(text) // max(1, counter(text)))
    width = max(1, max_tokens * ratio)
    return [text[start : start + width] for start in range(0, len(text), width)]


def token_counter(model: str = "text-embedding-3-small") -> TokenCounter:
    """Return a token counter for `model`, or a character estimate.

    `tiktoken` downloads its encoding table on first use, which fails on a host
    with no network. Falling back to a four-characters-per-token estimate keeps
    chunking possible there; it only affects how tightly chunks are packed, not
    whether the text or its locators are correct.
    """
    try:
        import tiktoken

        try:
            encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            encoding = tiktoken.get_encoding("cl100k_base")
        return lambda text: len(encoding.encode(text, disallowed_special=()))
    except Exception as exc:  # noqa: BLE001 - any failure must stay non-fatal
        logger.warning(
            "tiktoken unavailable (%s); estimating tokens as characters/4.", exc
        )
        return lambda text: max(1, len(text) // 4)
