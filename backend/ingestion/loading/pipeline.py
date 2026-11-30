"""Order the writes to MinIO, PostgreSQL, and Qdrant so a re-run repairs itself.

The three stores cannot share a transaction, so the sequence is chosen to make
every intermediate state recoverable rather than to make the happy path short:

1. **Raw bytes to MinIO.** Verified against the recorded hash first, and written
   under a content-addressed key, so this step is a no-op when the bytes are
   already there.
2. **Registry row and chunk text to PostgreSQL**, in one transaction. That same
   statement clears `vectors_indexed_at`, which marks the document as *not
   searchable yet*.
3. **Vectors to Qdrant**, under ids derived from the document id and chunk index,
   so a repeat overwrites instead of duplicating. Points left over from a longer
   previous version are pruned.
4. **The marker.** Only now does `vectors_indexed_at` get set.

A failure at any point leaves the document marked stale, so the next run redoes
it. The inverse order — marking first, indexing after — would let a crash record
a document as searchable when its vectors were never written.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ingestion.chunking import Chunk
from ingestion.embedding import EmbeddingError
from ingestion.loading import ids, minio_store, postgres_registry
from ingestion.loading import qdrant_index as vectors
from ingestion.loading.artifacts import Artifact, verify_raw
from ingestion.loading.classify import headings_from_blocks
from ingestion.loading.postgres_registry import ChunkRow, DocumentState
from ingestion.loading.tags import TagPolicy
from ingestion.retrieval.sparse import encode as encode_sparse

logger = logging.getLogger(__name__)


@dataclass
class LoadReport:
    """Counters and per-document outcomes for one load run."""

    discovered: int = 0
    loaded: int = 0
    skipped: int = 0
    failed: int = 0
    chunks: int = 0
    uploaded: int = 0
    rows: list[dict[str, Any]] = field(default_factory=list)

    def record(self, **row: object) -> None:
        self.rows.append(row)

    @property
    def errors(self) -> list[dict[str, Any]]:
        return [row for row in self.rows if row.get("status") == "failed"]


@dataclass(frozen=True, slots=True)
class LoadContext:
    """Everything a document load needs besides the document itself."""

    store: minio_store.RawObjectStore
    vector_client: Any
    collection: str
    embedder: Any
    policy: TagPolicy
    source_id: int
    job_id: Any = None
    force: bool = False
    reclassify: bool = False
    upsert_batch_size: int = 100


def load_document(
    conn,
    artifact: Artifact,
    chunks: Sequence[Chunk],
    ctx: LoadContext,
    report: LoadReport,
) -> None:
    """Persist one document across the three stores, or leave it untouched."""
    state = postgres_registry.document_state(
        conn, source_type=artifact.source_type, external_id=artifact.external_id
    )

    if not ctx.force and already_current(state, artifact, ctx.embedder.model):
        report.skipped += 1
        logger.info(
            "skip  %s (unchanged, %d chunks)", artifact.filename, state.chunk_count
        )
        report.record(
            status="skipped",
            filename=artifact.filename,
            external_id=artifact.external_id,
            document_id=str(state.document_id),
            reason="unchanged since last load",
        )
        return

    if not chunks:
        report.skipped += 1
        logger.info("skip  %s (no extractable text)", artifact.filename)
        report.record(
            status="skipped",
            filename=artifact.filename,
            external_id=artifact.external_id,
            reason="extraction produced no text to chunk",
        )
        return

    key = _store_raw(artifact, ctx, report)
    tag_name = _tag_for(artifact, state, ctx)
    document_id = _write_registry(conn, artifact, chunks, ctx, key, tag_name)
    tag_id = postgres_registry.tag_id_for(conn, tag_name)
    rows = _chunk_rows(document_id, chunks, tag_id=tag_id)
    postgres_registry.replace_chunks(
        conn, document_id, rows, embedding_model=ctx.embedder.model
    )
    conn.commit()

    _write_vectors(artifact, chunks, rows, ctx, document_id, tag_name)

    postgres_registry.mark_vectors_indexed(
        conn, document_id, embedding_model=ctx.embedder.model
    )
    conn.commit()

    report.loaded += 1
    report.chunks += len(chunks)
    logger.info("ok    %s  %d chunks, tag=%s", artifact.filename, len(chunks), tag_name)
    report.record(
        status="loaded",
        filename=artifact.filename,
        external_id=artifact.external_id,
        document_id=str(document_id),
        tag=tag_name,
        chunks=len(chunks),
        minio_key=key,
    )


def already_current(
    state: DocumentState | None, artifact: Artifact, embedding_model: str
) -> bool:
    """True when all three stores already hold this exact content.

    Every condition matters: the same bytes, vectors confirmed present, built by
    the model this run would use, a raw object recorded, and at least one chunk.
    Anything less means part of the load is missing, and skipping would leave it
    missing permanently.
    """
    return (
        state is not None
        and state.file_hash_sha256 == artifact.sha256
        and state.vectors_indexed_at is not None
        and state.embedding_model == embedding_model
        and state.minio_key is not None
        and state.chunk_count > 0
    )


def _store_raw(artifact: Artifact, ctx: LoadContext, report: LoadReport) -> str:
    raw_path = verify_raw(artifact)
    key = minio_store.object_key(
        source_type=artifact.source_type,
        sha256=artifact.sha256,
        filename=artifact.stored_filename,
    )
    if ctx.store.put_if_absent(
        key,
        raw_path,
        content_type=artifact.mime_type,
        metadata={"drive-file-id": artifact.external_id, "sha256": artifact.sha256},
    ):
        report.uploaded += 1
    return key


def _tag_for(artifact: Artifact, state: DocumentState | None, ctx: LoadContext) -> str:
    """Resolve the tag, keeping an existing classification unless told otherwise.

    A load must not silently reclassify a document an administrator has already
    placed: widening a tag grants read access to every role that holds it.
    """
    resolved = ctx.policy.resolve(
        artifact.folder_path,
        filename=artifact.filename,
        headings=headings_from_blocks(artifact.blocks),
    )
    if state is None or state.tag_name == resolved:
        return resolved

    if ctx.reclassify:
        logger.warning(
            "Reclassifying %s from %r to %r.",
            artifact.filename,
            state.tag_name,
            resolved,
        )
        return resolved

    logger.warning(
        "%s stays tagged %r (rules resolved %r); pass --reclassify to change it.",
        artifact.filename,
        state.tag_name,
        resolved,
    )
    return state.tag_name


def _write_registry(
    conn,
    artifact: Artifact,
    chunks: Sequence[Chunk],
    ctx: LoadContext,
    key: str,
    tag_name: str,
) -> Any:
    return postgres_registry.upsert_document(
        conn,
        source_type=artifact.source_type,
        external_id=artifact.external_id,
        filename=artifact.filename,
        mime_type=artifact.mime_type,
        source_uri=str(artifact.source.get("source_uri") or ""),
        minio_key=key,
        tag_id=postgres_registry.tag_id_for(conn, tag_name),
        file_hash_sha256=artifact.sha256,
        source_id=ctx.source_id,
        external_modified_at=parse_timestamp(artifact.source.get("modified_time")),
        job_id=ctx.job_id,
        chunk_count=len(chunks),
    )


def _chunk_rows(
    document_id: Any, chunks: Sequence[Chunk], *, tag_id: int
) -> list[ChunkRow]:
    return [
        ChunkRow(
            chunk_id=ids.chunk_id(document_id, chunk.index),
            chunk_index=chunk.index,
            text=chunk.text,
            token_count=chunk.token_count,
            section_heading=chunk.heading,
            source_locators=chunk.locators,
            qdrant_point_id=ids.point_id(document_id, chunk.index),
            tag_id=tag_id,
        )
        for chunk in chunks
    ]


def _write_vectors(
    artifact: Artifact,
    chunks: Sequence[Chunk],
    rows: Sequence[ChunkRow],
    ctx: LoadContext,
    document_id: Any,
    tag_name: str,
) -> None:
    embedded = ctx.embedder.embed([chunk.text for chunk in chunks])
    if len(embedded) != len(chunks):
        raise EmbeddingError(
            f"Embedder returned {len(embedded)} vectors for {len(chunks)} chunks"
        )

    points = [
        vectors.VectorPoint(
            point_id=str(row.qdrant_point_id),
            vector=list(vector),
            sparse=encode_sparse(chunk.text),
            payload=payload_for(artifact, chunk, row, document_id, tag_name),
        )
        for chunk, row, vector in zip(chunks, rows, embedded, strict=True)
    ]
    vectors.upsert_points(
        ctx.vector_client,
        ctx.collection,
        points,
        batch_size=ctx.upsert_batch_size,
    )
    vectors.delete_points_beyond(
        ctx.vector_client, ctx.collection, str(document_id), len(points)
    )


def payload_for(
    artifact: Artifact,
    chunk: Chunk,
    row: ChunkRow,
    document_id: Any,
    tag: str,
    tags: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Build the Qdrant payload: identifiers, the tag, and nothing readable.

    Only what a filter or a follow-up lookup needs. Everything human-readable —
    text, heading, filename, folder — is reachable from PostgreSQL through
    `chunk_id`, and retrieval has to go there anyway to read the text, so
    duplicating it here would buy nothing and widen what a Qdrant compromise
    exposes. See `ingestion/loading/qdrant_index.py`.
    """
    names = [name for name in (tags or (tag,)) if name]
    stored: str | list[str] = names if len(names) > 1 else (names[0] if names else tag)
    return {
        "chunk_id": str(row.chunk_id),
        "document_id": str(document_id),
        "chunk_index": chunk.index,
        "tag": stored,
        "source_type": artifact.source_type,
    }


def parse_timestamp(value: object) -> datetime | None:
    """Parse a Drive RFC 3339 timestamp. `fromisoformat` handles the `Z`."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        logger.debug("Unparseable timestamp %r; storing NULL.", value)
        return None
