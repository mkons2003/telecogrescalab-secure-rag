"""Qdrant: vectors plus the metadata needed to filter and to cite them.

Two decisions shape the payload.

**Nothing readable is stored here.** The payload is identifiers, the RBAC tag,
and the source type — no text, no heading, no filename, no folder path. Qdrant
has no per-caller authorization of its own: any client that can reach the
collection can read every payload in it. Keeping the payload opaque means an
exposed port leaks which classifications exist and how many chunks there are, not
the association's minutes. Everything a citation needs is in `document_chunks`,
which retrieval reads anyway to get the text, so mirroring it here would widen
the exposure while saving no work.

**The filter fields are indexed.** Every search is pre-filtered by the caller's
granted tags (INV-1). Without a payload index on `tag`, Qdrant evaluates that
filter by scanning, which makes the secure path the slow path — exactly the
pressure that leads someone to "temporarily" drop the filter. `document_id` and
`chunk_index` are indexed because they are how a document's points are replaced
and pruned.

Writes are idempotent through deterministic point ids: re-running upserts the
same ids with the same payload. Because a document can also *shrink* between
runs, the upsert is followed by deleting any point of that document whose chunk
index is beyond the new count, otherwise the tail of the previous version would
stay searchable forever.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_COLLECTION = "telecogresca_chunks"

# Payload fields that must be filterable, with the schema Qdrant needs for each.
# `chunk_index` is an integer because it is filtered by range, not by equality.
INDEXED_PAYLOAD_FIELDS = {
    "tag": "keyword",
    "document_id": "keyword",
    "source_type": "keyword",
    "chunk_index": "integer",
}


class VectorStoreError(RuntimeError):
    """The vector store could not be reached or written to."""


@dataclass(frozen=True, slots=True)
class VectorPoint:
    """One chunk's vector and its filter/citation payload."""

    point_id: str
    vector: list[float]
    payload: dict[str, Any]


def build_client(settings, *, location: str | None = None):
    """Create a Qdrant client, or open a local one when `location` is given."""
    from qdrant_client import QdrantClient

    if location is not None:
        return QdrantClient(location=location)
    return QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)


def ensure_collection(client, name: str, dimensions: int) -> None:
    """Create the collection and its payload indexes if they are missing.

    An existing collection whose vector width differs is reported rather than
    recreated: dropping it would silently discard every previously indexed
    document, and mixing widths is not possible anyway.
    """
    from qdrant_client import models

    existing = _vector_size(client, name)
    if existing is None:
        try:
            client.create_collection(
                collection_name=name,
                vectors_config=models.VectorParams(
                    size=dimensions, distance=models.Distance.COSINE
                ),
            )
        except Exception as exc:  # reported with context below
            raise VectorStoreError(f"Cannot create collection {name!r}: {exc}") from exc
        logger.info("Created Qdrant collection %s (%d dims).", name, dimensions)
    elif existing != dimensions:
        raise VectorStoreError(
            f"Collection {name!r} holds {existing}-dimensional vectors but this "
            f"run produces {dimensions}. Embeddings from different models are "
            "not comparable; use a separate collection or drop this one "
            "deliberately."
        )

    for field, schema in INDEXED_PAYLOAD_FIELDS.items():
        try:
            client.create_payload_index(
                collection_name=name, field_name=field, field_schema=schema
            )
        except Exception as exc:  # noqa: BLE001 - already-indexed is not an error
            logger.debug("Payload index on %s not created: %s", field, exc)


def _vector_size(client, name: str) -> int | None:
    """Vector width of an existing collection, or None if it does not exist.

    An unreachable server must not be mistaken for a missing collection: that
    reading would send the run on to `create_collection` and surface the outage
    as an unrelated failure deep in the client library.
    """
    try:
        info = client.get_collection(collection_name=name)
    except Exception as exc:
        if not _is_missing_collection(exc):
            raise VectorStoreError(
                f"Cannot reach the vector store to inspect {name!r}: {exc}"
            ) from exc
        return None

    params = info.config.params.vectors
    # A single unnamed vector yields VectorParams; named vectors yield a dict.
    if isinstance(params, dict):
        return next((value.size for value in params.values()), None)
    return getattr(params, "size", None)


def _is_missing_collection(exc: Exception) -> bool:
    """True only for "no such collection", not for any other failure.

    The server answers 404; the local in-process client raises a plain
    ValueError instead, so both shapes have to be recognised.
    """
    from qdrant_client.http.exceptions import UnexpectedResponse

    if isinstance(exc, UnexpectedResponse):
        return exc.status_code == 404
    return isinstance(exc, ValueError) and "not found" in str(exc).lower()


def upsert_points(client, name: str, points: Sequence[VectorPoint]) -> None:
    if not points:
        return
    from qdrant_client import models

    try:
        client.upsert(
            collection_name=name,
            points=[
                models.PointStruct(
                    id=point.point_id, vector=point.vector, payload=point.payload
                )
                for point in points
            ],
            wait=True,
        )
    except Exception as exc:  # reported with context below
        raise VectorStoreError(f"Cannot upsert into {name!r}: {exc}") from exc


def delete_points_beyond(client, name: str, document_id: str, keep: int) -> None:
    """Remove points left over from a longer previous version of a document."""
    from qdrant_client import models

    try:
        client.delete(
            collection_name=name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=document_id),
                        ),
                        models.FieldCondition(
                            key="chunk_index", range=models.Range(gte=keep)
                        ),
                    ]
                )
            ),
            wait=True,
        )
    except Exception as exc:  # reported with context below
        raise VectorStoreError(
            f"Cannot prune stale points of {document_id} in {name!r}: {exc}"
        ) from exc


def count_document_points(client, name: str, document_id: str) -> int:
    from qdrant_client import models

    result = client.count(
        collection_name=name,
        count_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id", match=models.MatchValue(value=document_id)
                )
            ]
        ),
        exact=True,
    )
    return int(result.count)
