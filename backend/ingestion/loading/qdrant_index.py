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

Each point has two vectors. `dense` is the embedding. `bm25` is a sparse
lexical vector (token hashes and term frequencies), not a copy of the text.
Qdrant fuses the two at query time. The payload is unchanged: still no
readable content.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ingestion.retrieval.hybrid import DENSE_VECTOR
from ingestion.retrieval.hybrid import SPARSE_VECTOR as BM25_VECTOR
from ingestion.retrieval.sparse import SparseVector

logger = logging.getLogger(__name__)

DEFAULT_COLLECTION = "telecogresca_chunks"
# Qdrant's HTTP body cap is 32 MiB. One dense+sparse point is small, but a
# spreadsheet of thousands of rows is not. Every upsert goes through this size
# regardless of file type; a rejected batch is halved and retried.
DEFAULT_UPSERT_BATCH = 100
_PAYLOAD_TOO_LARGE = ("payload is larger than allowed", "payload too large")
_TRANSIENT_STATUS = frozenset({408, 429, 502, 503, 504})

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
    """One chunk's dense vector, optional BM25 vector, and filter payload."""

    point_id: str
    vector: list[float]
    payload: dict[str, Any]
    sparse: SparseVector | None = None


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
    existing, has_sparse = _schema(client, name)
    if existing is None:
        _create_hybrid_collection(client, name, dimensions)
        logger.info(
            "Created Qdrant collection %s (%d-dim dense + bm25).", name, dimensions
        )
    elif existing != dimensions:
        raise VectorStoreError(
            f"Collection {name!r} holds {existing}-dimensional vectors but this "
            f"run produces {dimensions}. Embeddings from different models are "
            "not comparable; use a separate collection or drop this one "
            "deliberately."
        )
    elif not has_sparse:
        raise VectorStoreError(
            f"Collection {name!r} has a dense vector only. Hybrid search needs "
            f"a named {DENSE_VECTOR!r} vector and a {BM25_VECTOR!r} sparse "
            "vector. Drop the collection and reload; do not keep searching a "
            "dense-only index."
        )

    for field, schema in INDEXED_PAYLOAD_FIELDS.items():
        try:
            client.create_payload_index(
                collection_name=name, field_name=field, field_schema=schema
            )
        except Exception as exc:  # noqa: BLE001 - already-indexed is not an error
            logger.debug("Payload index on %s not created: %s", field, exc)


def _create_hybrid_collection(client, name: str, dimensions: int) -> None:
    """Create dense + sparse. Retry without server-side IDF if the server is old."""
    from qdrant_client import models

    dense = {
        DENSE_VECTOR: models.VectorParams(size=dimensions, distance=models.Distance.COSINE)
    }
    try:
        client.create_collection(
            collection_name=name,
            vectors_config=dense,
            sparse_vectors_config={BM25_VECTOR: _sparse_params(models, idf=True)},
        )
    except Exception as with_idf:  # noqa: BLE001 - older Qdrant builds reject IDF modifier
        logger.info(
            "BM25 IDF modifier refused (%s); creating the sparse channel without it.",
            with_idf,
        )
        _drop_failed_create(client, name)
        try:
            client.create_collection(
                collection_name=name,
                vectors_config=dense,
                sparse_vectors_config={BM25_VECTOR: _sparse_params(models, idf=False)},
            )
        except Exception as exc:
            raise VectorStoreError(f"Cannot create collection {name!r}: {exc}") from exc


def _drop_failed_create(client, name: str) -> None:
    """Remove a collection left behind by a create that then rejected IDF."""
    try:
        client.delete_collection(collection_name=name)
    except Exception:  # noqa: BLE001 - it may never have been created
        logger.debug("No partial collection %s to remove.", name)


def _sparse_params(models, *, idf: bool):
    if idf and hasattr(models, "Modifier"):
        return models.SparseVectorParams(modifier=models.Modifier.IDF)
    return models.SparseVectorParams()


def _schema(client, name: str) -> tuple[int | None, bool]:
    """`(dense width, has bm25)`. `(None, False)` when the collection is absent."""
    try:
        info = client.get_collection(collection_name=name)
    except Exception as exc:
        if not _is_missing_collection(exc):
            raise VectorStoreError(
                f"Cannot reach the vector store to inspect {name!r}: {exc}"
            ) from exc
        return None, False

    params = info.config.params.vectors
    if isinstance(params, dict):
        dense = params.get(DENSE_VECTOR)
        size = getattr(dense, "size", None) if dense is not None else None
        if size is None:
            size = next((getattr(value, "size", None) for value in params.values()), None)
    else:
        size = getattr(params, "size", None)

    sparse = getattr(info.config.params, "sparse_vectors", None) or {}
    return size, BM25_VECTOR in sparse


def _is_missing_collection(exc: Exception) -> bool:
    """True only for "no such collection", not for any other failure.

    The server answers 404; the local in-process client raises a plain
    ValueError instead, so both shapes have to be recognised.
    """
    from qdrant_client.http.exceptions import UnexpectedResponse

    if isinstance(exc, UnexpectedResponse):
        return exc.status_code == 404
    return isinstance(exc, ValueError) and "not found" in str(exc).lower()


def upsert_points(
    client,
    name: str,
    points: Sequence[VectorPoint],
    *,
    batch_size: int = DEFAULT_UPSERT_BATCH,
) -> None:
    """Write points in bounded batches. Never one HTTP body per document."""
    if not points:
        return
    from qdrant_client import models

    size = max(1, int(batch_size))
    structs = [
        models.PointStruct(
            id=point.point_id,
            vector=_named_vector(point, models),
            payload=point.payload,
        )
        for point in points
    ]
    if len(structs) > size:
        logger.info(
            "Upserting %d points into %s in batches of %d.",
            len(structs),
            name,
            size,
        )
    for start in range(0, len(structs), size):
        _upsert_window(client, name, structs[start : start + size])


def _upsert_window(client, name: str, batch: Sequence[Any], *, attempts: int = 3) -> None:
    """Send one batch; split it if the server rejects the payload size."""
    try:
        client.upsert(collection_name=name, points=list(batch), wait=True)
        return
    except Exception as exc:
        if _is_payload_too_large(exc):
            if len(batch) == 1:
                raise VectorStoreError(
                    f"Cannot upsert into {name!r}: a single point exceeds the "
                    f"server payload limit: {exc}"
                ) from exc
            mid = max(1, len(batch) // 2)
            logger.warning(
                "Qdrant rejected %d points as too large; retrying as %d + %d.",
                len(batch),
                mid,
                len(batch) - mid,
            )
            _upsert_window(client, name, batch[:mid])
            _upsert_window(client, name, batch[mid:])
            return
        if attempts > 1 and _is_transient(exc):
            logger.warning(
                "Retrying Qdrant upsert of %d points into %s after %s",
                len(batch),
                name,
                exc,
            )
            _upsert_window(client, name, batch, attempts=attempts - 1)
            return
        raise VectorStoreError(f"Cannot upsert into {name!r}: {exc}") from exc


def _is_payload_too_large(exc: Exception) -> bool:
    text = str(exc).lower()
    if any(marker in text for marker in _PAYLOAD_TOO_LARGE):
        return True
    status = getattr(exc, "status_code", None)
    return status == 413


def _is_transient(exc: Exception) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return True
    status = getattr(exc, "status_code", None)
    if status in _TRANSIENT_STATUS:
        return True
    text = str(exc).lower()
    return "timed out" in text or "temporarily unavailable" in text or "connection reset" in text


def _named_vector(point: VectorPoint, models) -> dict[str, Any]:
    named: dict[str, Any] = {DENSE_VECTOR: point.vector}
    if point.sparse is not None and point.sparse.indices:
        named[BM25_VECTOR] = models.SparseVector(
            indices=list(point.sparse.indices),
            values=list(point.sparse.values),
        )
    return named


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


def delete_document_points(client, name: str, document_id: str) -> None:
    """Remove every point of a document (used when it is soft-deleted)."""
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
                        )
                    ]
                )
            ),
            wait=True,
        )
    except Exception as exc:  # reported with context below
        raise VectorStoreError(
            f"Cannot delete points of {document_id} in {name!r}: {exc}"
        ) from exc


def set_document_tags(client, name: str, document_id: str, tags: Sequence[str]) -> None:
    """Rewrite the RBAC payload of a document without re-embedding it.

    One tag stays a string, so points written by the Drive loader keep their
    shape. Several tags become a list; `MatchAny` matches either shape.
    """
    from qdrant_client import models

    names = [tag for tag in tags if tag]
    if not names:
        raise VectorStoreError(f"Refusing to clear the tag payload of {document_id}.")
    stored: str | list[str] = names if len(names) > 1 else names[0]
    try:
        client.set_payload(
            collection_name=name,
            payload={"tag": stored},
            points=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
            wait=True,
        )
    except Exception as exc:
        raise VectorStoreError(
            f"Cannot update tags of {document_id} in {name!r}: {exc}"
        ) from exc
