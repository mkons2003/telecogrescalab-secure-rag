"""Sparse lexical vectors for Qdrant's BM25 channel.

Dense embeddings smear a rare proper name across a long chunk, so "Top Raices"
can lose to a semantically nearby paragraph that never contains the name. A
sparse vector keeps the tokens themselves: each token is hashed to a stable
index and stored with its BM25 term-frequency saturation. Qdrant 1.15+
multiplies that by the corpus IDF (`Modifier.IDF`); older servers still score
the overlap by a sparse dot product.

The vector is not readable text. The Qdrant payload stays identifiers only.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass

# Letters and digits, including Catalan accents. A one-character token is noise.
_TOKEN = re.compile(r"[0-9A-Za-zÀ-ÿ]+")
_K1 = 1.2


@dataclass(frozen=True, slots=True)
class SparseVector:
    """Indices and weights, already aggregated and sorted."""

    indices: tuple[int, ...]
    values: tuple[float, ...]


def tokenize(text: str) -> list[str]:
    """Case-folded tokens. Nothing is dropped for being a name or a number."""
    return [token.casefold() for token in _TOKEN.findall(text) if len(token) > 1]


def encode(text: str) -> SparseVector:
    """BM25 term-frequency component of `text`. IDF is applied by Qdrant."""
    counts: dict[int, int] = {}
    for token in tokenize(text):
        index = zlib.crc32(token.encode("utf-8")) & 0x7FFFFFFF
        counts[index] = counts.get(index, 0) + 1

    indices: list[int] = []
    values: list[float] = []
    for index, frequency in sorted(counts.items()):
        indices.append(index)
        values.append(frequency * (_K1 + 1) / (frequency + _K1))
    return SparseVector(tuple(indices), tuple(values))
