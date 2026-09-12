"""Embedding generation.

Two implementations, chosen explicitly rather than by fallback:

- `OpenAIEmbedder` is the real one, batching requests and retrying the
  transient failures that a long load run will hit.
- `DeterministicEmbedder` produces reproducible vectors from a hash and exists
  so the load pipeline can be exercised end to end without a paid API or a
  network. Its vectors carry no meaning, so it is never selected implicitly:
  the caller has to name it, and the name it records in
  `document_chunks.embedding_model` makes any collection built with it
  obvious in the database.

The model name travels with the vectors into PostgreSQL because a collection
holding two models' vectors is silently broken — cosine distance between
embeddings from different models is noise. The loader compares the recorded
name against the requested one and re-embeds when they differ.
"""

from __future__ import annotations

import hashlib
import logging
import math
import struct
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

logger = logging.getLogger(__name__)

DETERMINISTIC_MODEL = "deterministic-sha256"

# Dimensions for the OpenAI models this project uses. `text-embedding-3-*`
# accepts a shorter output via the `dimensions` parameter.
MODEL_DIMENSIONS = {
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
}


@runtime_checkable
class Embedder(Protocol):
    """Anything that can turn texts into vectors of a fixed width."""

    model: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class EmbeddingError(RuntimeError):
    """Embedding could not be produced for a batch."""


def build_embedder(
    model: str,
    *,
    api_key: str = "",
    dimensions: int | None = None,
    batch_size: int = 64,
) -> Embedder:
    """Return the embedder named by `model`."""
    if model == DETERMINISTIC_MODEL:
        return DeterministicEmbedder(dimensions=dimensions or 1536)

    if not api_key:
        raise EmbeddingError(
            f"Model {model!r} needs OPENAI_API_KEY. Set it in .env, or pass "
            f"--embedding-model {DETERMINISTIC_MODEL} to exercise the pipeline "
            "with reproducible non-semantic vectors."
        )
    return OpenAIEmbedder(
        model=model,
        api_key=api_key,
        dimensions=dimensions or MODEL_DIMENSIONS.get(model, 1536),
        batch_size=batch_size,
    )


class OpenAIEmbedder:
    """Batched OpenAI embeddings."""

    def __init__(
        self, *, model: str, api_key: str, dimensions: int, batch_size: int = 64
    ) -> None:
        from openai import OpenAI

        self.model = model
        self.dimensions = dimensions
        self._batch_size = max(1, batch_size)
        self._client = OpenAI(api_key=api_key)
        self._call = self._build_retrying_call()

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = list(texts[start : start + self._batch_size])
            try:
                vectors.extend(self._call(batch))
            except Exception as exc:  # reported with context below
                raise EmbeddingError(f"OpenAI embedding failed: {exc}") from exc
        return vectors

    def _build_retrying_call(self):
        from openai import APIConnectionError, APIStatusError, RateLimitError
        from tenacity import (
            retry,
            retry_if_exception,
            stop_after_attempt,
            wait_exponential,
        )

        def transient(exc: BaseException) -> bool:
            """Retry rate limits and server faults, nothing else.

            A rejected API key or an over-long input fails the same way on every
            attempt, so retrying it only delays the error report.
            """
            if isinstance(exc, (RateLimitError, APIConnectionError)):
                return True
            return isinstance(exc, APIStatusError) and exc.status_code >= 500

        @retry(
            retry=retry_if_exception(transient),
            stop=stop_after_attempt(5),
            wait=wait_exponential(multiplier=1, min=2, max=30),
            reraise=True,
        )
        def call(batch: list[str]) -> list[list[float]]:
            response = self._client.embeddings.create(
                model=self.model, input=batch, dimensions=self.dimensions
            )
            return [item.embedding for item in response.data]

        return call


class DeterministicEmbedder:
    """Reproducible pseudo-embeddings for offline pipeline verification.

    The vector is derived from a SHA-256 stream over the text, so the same text
    always yields the same unit vector and a re-run upserts identical values.
    Distances between two of these vectors mean nothing.
    """

    def __init__(self, *, dimensions: int = 1536) -> None:
        self.model = DETERMINISTIC_MODEL
        self.dimensions = dimensions
        logger.warning(
            "Using %s: vectors are reproducible but carry no semantic meaning, "
            "so similarity search over them is not valid.",
            DETERMINISTIC_MODEL,
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._one(text) for text in texts]

    def _one(self, text: str) -> list[float]:
        values: list[float] = []
        counter = 0
        seed = text.encode("utf-8")
        while len(values) < self.dimensions:
            digest = hashlib.sha256(seed + counter.to_bytes(4, "big")).digest()
            # Eight float32s per digest, mapped into [-1, 1).
            for offset in range(0, 32, 4):
                (raw,) = struct.unpack(">I", digest[offset : offset + 4])
                values.append(raw / 2**31 - 1.0)
            counter += 1

        values = values[: self.dimensions]
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        return [value / norm for value in values]
