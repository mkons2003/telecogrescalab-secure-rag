"""Persist prepared messages with the same order as a Drive load.

MinIO, then PostgreSQL, then Qdrant, then the indexed marker. An attachment
whose bytes or extracted text are already a document is linked, not stored
again. Its tags grow only when the message itself was classified: a message
that fell through to `restricted` must not widen a Drive file.
"""

from __future__ import annotations

import hashlib
import logging
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ingestion.chunking import chunk_blocks
from ingestion.cleaners.pii import sanitize_document, sanitize_text
from ingestion.extraction.registry import EXTENSION_FALLBACKS, EXTRACTORS
from ingestion.extraction.spreadsheet import extract as extract_spreadsheet
from ingestion.loading import ids, minio_store, postgres_registry
from ingestion.loading import qdrant_index as vectors
from ingestion.loading.postgres_registry import ChunkRow
from ingestion.mail.prepare import PreparedMessage
from ingestion.retrieval.sparse import encode as encode_sparse

logger = logging.getLogger(__name__)

MAX_ATTACHMENT_BYTES = 8 * 1024 * 1024
SOURCE_TYPE = "email"
_SKIPPED_TYPES = ("video/", "audio/")


@dataclass
class MailLoadContext:
    """Connections one mail load needs. Built by the command-line script."""

    store: Any
    vector_client: Any
    collection: str
    embedder: Any
    source_id: int
    job_id: Any = None
    force: bool = False
    max_tokens: int = 256
    overlap_tokens: int = 24
    upsert_batch_size: int = 100
    max_attachment_bytes: int = MAX_ATTACHMENT_BYTES


def text_fingerprint(text: str) -> str:
    folded = re.sub(r"\s+", " ", text).strip().casefold()
    if not folded:
        return ""
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()


def load_message(conn, prepared: PreparedMessage, ctx) -> str:
    """Store one message. Returns `loaded`, `skipped` or `linked-only`."""
    message = prepared.message
    state = postgres_registry.document_state(
        conn, source_type=SOURCE_TYPE, external_id=message.message_id
    )
    if not ctx.force and _current(state, message.raw_sha256, ctx.embedder.model):
        logger.info("skip  %s", message.message_id)
        return "skipped"

    key = _store_raw(
        ctx,
        message.raw_sha256,
        message.raw or prepared.text.encode("utf-8"),
        filename="message.eml",
    )
    document_id = postgres_registry.upsert_document(
        conn,
        source_type=SOURCE_TYPE,
        external_id=message.message_id,
        filename=_filename(message),
        mime_type="message/rfc822",
        source_uri=f"mailto:{message.message_id}",
        minio_key=key,
        tag_id=postgres_registry.tag_id_for(conn, prepared.tags.primary),
        file_hash_sha256=message.raw_sha256,
        source_id=ctx.source_id,
        external_modified_at=message.sent_at,
        job_id=ctx.job_id,
        chunk_count=0,
    )
    postgres_registry.set_document_tags(conn, document_id, prepared.tags.tags)
    postgres_registry.set_text_fingerprint(
        conn, document_id, text_fingerprint(prepared.text)
    )
    _metadata(conn, document_id, prepared)
    _person(conn, prepared)

    chunks = _chunks(prepared.text, _filename(message), ctx)
    if not chunks:
        conn.commit()
        return "skipped"
    rows = _rows(document_id, chunks, postgres_registry.tag_id_for(conn, prepared.tags.primary))
    postgres_registry.replace_chunks(
        conn, document_id, rows, embedding_model=ctx.embedder.model
    )
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE documents SET chunk_count = %s WHERE document_id = %s",
            (len(rows), document_id),
        )

    _write_vectors(ctx, prepared, chunks, rows, document_id)
    widened = _attachments(conn, ctx, prepared, document_id)
    for document_id_widened, tags in widened:
        vectors.set_document_tags(
            ctx.vector_client, ctx.collection, document_id_widened, tags
        )
    postgres_registry.mark_vectors_indexed(
        conn, document_id, embedding_model=ctx.embedder.model
    )
    conn.commit()
    logger.info(
        "ok    %s  %d chunks, tags=%s",
        message.subject or message.message_id,
        len(chunks),
        ",".join(prepared.tags.tags),
    )
    return "loaded"


def _current(state, sha256: str, model: str) -> bool:
    """Same skip rule as a Drive load: same bytes, vectors confirmed."""
    return (
        state is not None
        and state.file_hash_sha256 == sha256
        and state.vectors_indexed_at is not None
        and state.embedding_model == model
        and state.minio_key is not None
        and state.chunk_count > 0
    )


def _filename(message) -> str:
    subject = re.sub(r"\s+", " ", message.subject).strip() or message.message_id
    return subject[:180]


def _store_raw(
    ctx, sha256: str, data: bytes, *, filename: str, content_type: str = "message/rfc822"
) -> str:
    safe = re.sub(r"[^0-9A-Za-z._-]+", "_", filename).strip("._")[:80] or "message.eml"
    key = minio_store.object_key(source_type=SOURCE_TYPE, sha256=sha256, filename=safe)
    path = _spill(data)
    try:
        ctx.store.put_if_absent(key, path, content_type=content_type)
    finally:
        path.unlink(missing_ok=True)
    return key


def _spill(data: bytes) -> Path:
    handle = tempfile.NamedTemporaryFile(delete=False)
    try:
        handle.write(data)
    finally:
        handle.close()
    return Path(handle.name)


def _metadata(conn, document_id, prepared: PreparedMessage) -> None:
    message = prepared.message
    postgres_registry.upsert_email_metadata(
        conn,
        document_id=document_id,
        message_id=message.message_id,
        thread_id=message.thread_id or message.message_id,
        subject=message.subject or "(sense assumpte)",
        sender_email=message.sender_email or "unknown@invalid",
        sender_name=message.sender_name,
        recipients=list(dict.fromkeys((*message.to, *message.cc))),
        in_reply_to=message.in_reply_to,
        sent_at=message.sent_at or datetime(1970, 1, 1, tzinfo=UTC),
        has_attachments=bool(message.attachments),
        labels=message.labels,
    )


def _person(conn, prepared: PreparedMessage) -> None:
    message = prepared.message
    signature = message.signature
    email = (signature.email if signature and signature.email else message.sender_email)
    name = (signature.name if signature and signature.name else message.sender_name)
    role = signature.role if signature else ""
    postgres_registry.upsert_person(
        conn,
        email=email,
        display_name=name,
        role_title=role,
        seen_at=message.sent_at or datetime.now(UTC),
    )


def _chunks(text: str, filename: str, ctx) -> tuple:
    redacted = sanitize_text(text)
    return chunk_blocks(
        [{"order": 0, "text": redacted, "locator": {"kind": "email"}, "heading": None}],
        max_tokens=ctx.max_tokens,
        overlap_tokens=ctx.overlap_tokens,
        document_name=filename,
    )


def _rows(document_id, chunks, tag_id: int) -> list[ChunkRow]:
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


def _write_vectors(ctx, prepared, chunks, rows, document_id) -> None:
    embedded = ctx.embedder.embed([chunk.text for chunk in chunks])
    tags = prepared.tags.tags
    stored: str | list[str] = list(tags) if len(tags) > 1 else tags[0]
    points = [
        vectors.VectorPoint(
            point_id=str(row.qdrant_point_id),
            vector=list(vector),
            sparse=encode_sparse(chunk.text),
            payload={
                "chunk_id": str(row.chunk_id),
                "document_id": str(document_id),
                "chunk_index": chunk.index,
                "tag": stored,
                "source_type": SOURCE_TYPE,
            },
        )
        for chunk, row, vector in zip(chunks, rows, embedded, strict=True)
    ]
    vectors.upsert_points(
        ctx.vector_client, ctx.collection, points, batch_size=ctx.upsert_batch_size
    )
    vectors.delete_points_beyond(
        ctx.vector_client, ctx.collection, str(document_id), len(points)
    )


def _attachments(conn, ctx, prepared: PreparedMessage, message_document_id) -> list[tuple[str, list[str]]]:
    """Link or ingest each attachment. Returns documents whose Qdrant tag changed."""
    widened: list[tuple[str, list[str]]] = []
    for attachment in prepared.message.attachments:
        fate, existing, extracted = _fate(conn, ctx, attachment)
        if fate == "name":
            logger.info("adjunt només nom  %s (%d bytes)", attachment.filename, attachment.size)
            continue
        if fate == "link" and existing:
            postgres_registry.link_email_attachment(
                conn, message_document_id, existing, attachment.filename
            )
            if prepared.tags.grants_access:
                tags = postgres_registry.add_document_tags(
                    conn, existing, prepared.tags.tags
                )
                widened.append((existing, tags))
                logger.info(
                    "adjunt ja existia  %s  -> etiquetes %s",
                    attachment.filename,
                    ", ".join(tags),
                )
            continue
        if extracted is None:
            continue
        created = _ingest_attachment(conn, ctx, prepared, attachment, extracted)
        if created:
            postgres_registry.link_email_attachment(
                conn, message_document_id, created, attachment.filename
            )
    return widened


def _fate(conn, ctx, attachment):
    if attachment.size > ctx.max_attachment_bytes or attachment.content_type.startswith(
        _SKIPPED_TYPES
    ):
        return "name", None, None
    existing = postgres_registry.find_document_id(conn, sha256=attachment.sha256)
    if existing:
        return "link", existing, None
    if not _supported(attachment):
        return "name", None, None
    extracted = _extract(attachment)
    if extracted is None or not extracted.text.strip():
        return "name", None, None
    fingerprint = text_fingerprint(extracted.text)
    same_text = postgres_registry.find_document_id(conn, fingerprint=fingerprint)
    if same_text:
        return "link", same_text, extracted
    return "ingest", None, extracted


def _supported(attachment) -> bool:
    if attachment.content_type in EXTRACTORS:
        return True
    name = attachment.filename.lower()
    return any(name.endswith(ext) for ext in EXTENSION_FALLBACKS)


def _extract(attachment):
    extractor = EXTRACTORS.get(attachment.content_type)
    if extractor is None:
        name = attachment.filename.lower()
        for extension, candidate in EXTENSION_FALLBACKS.items():
            if name.endswith(extension):
                extractor = candidate
                break
    if extractor is None:
        return None
    if extractor is extract_spreadsheet:
        document = extract_spreadsheet(attachment.content, filename=attachment.filename)
    else:
        document = extractor(attachment.content)
    return sanitize_document(document)


def _ingest_attachment(conn, ctx, prepared, attachment, extracted) -> Any:
    """A new document, born with the message's tags. Returns its id."""
    external_id = "blob:" + attachment.sha256
    blocks = [
        block.as_dict() if hasattr(block, "as_dict") else block for block in extracted.blocks
    ]
    # TextBlock.as_dict exists. Chunk from those blocks.
    from ingestion.chunking import chunk_blocks as chunk

    chunks = chunk(
        blocks,
        max_tokens=ctx.max_tokens,
        overlap_tokens=ctx.overlap_tokens,
        document_name=attachment.filename,
    )
    if not chunks:
        return None
    key = _store_raw(
        ctx,
        attachment.sha256,
        attachment.content,
        filename=attachment.filename,
        content_type=attachment.content_type,
    )
    document_id = postgres_registry.upsert_document(
        conn,
        source_type=SOURCE_TYPE,
        external_id=external_id,
        filename=attachment.filename,
        mime_type=attachment.content_type,
        source_uri=f"mailto:{prepared.message.message_id}",
        minio_key=key,
        tag_id=postgres_registry.tag_id_for(conn, prepared.tags.primary),
        file_hash_sha256=attachment.sha256,
        source_id=ctx.source_id,
        external_modified_at=prepared.message.sent_at,
        job_id=ctx.job_id,
        chunk_count=len(chunks),
    )
    postgres_registry.set_document_tags(conn, document_id, prepared.tags.tags)
    postgres_registry.set_text_fingerprint(
        conn, document_id, text_fingerprint(extracted.text)
    )
    rows = _rows(document_id, chunks, postgres_registry.tag_id_for(conn, prepared.tags.primary))
    postgres_registry.replace_chunks(
        conn, document_id, rows, embedding_model=ctx.embedder.model
    )
    _write_vectors(ctx, prepared, chunks, rows, document_id)
    postgres_registry.mark_vectors_indexed(
        conn, document_id, embedding_model=ctx.embedder.model
    )
    return document_id
