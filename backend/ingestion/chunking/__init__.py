"""Block-aware chunking that keeps each chunk's source locators intact."""

from ingestion.chunking.blocks import (
    DEFAULT_MAX_TOKENS,
    DEFAULT_OVERLAP_TOKENS,
    Chunk,
    chunk_blocks,
    contextualize,
    token_counter,
)

__all__ = [
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_OVERLAP_TOKENS",
    "Chunk",
    "chunk_blocks",
    "contextualize",
    "token_counter",
]
