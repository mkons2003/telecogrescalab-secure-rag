"""PostgreSQL: the document registry, the chunk text, and the RBAC tag.

This is the authoritative store. MinIO holds bytes and Qdrant holds vectors, but
the row in `documents` is what says a document exists, which tag governs it, and
which content hash is currently indexed.

Idempotency rests on the partial unique index from `002_ingestion_schema.sql`,
`(source_type, external_id) WHERE is_deleted = FALSE`, so a second load of the
same Drive file updates one row instead of inserting a twin.

Two behaviours here are deliberate rather than incidental:

- **The upsert clears `vectors_indexed_at`.** The three stores cannot share a
  transaction. Clearing the marker in the same statement that writes the new
  hash means a crash before the Qdrant upsert leaves the document marked stale,
  so the next run redoes it. The alternative — trusting the hash alone — makes a
  half-finished load look complete.
- **`tag_id` is written as given, and the caller decides what to give.** Whether
  a re-load may replace an existing classification is a policy question, not a
  storage one, so it is answered once in `pipeline._tag_for` rather than half
  here and half there. By default that function returns the tag already stored.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


class RegistryError(RuntimeError):
    """The registry rejected a write, or the schema is not as expected."""


@dataclass(frozen=True, slots=True)
class DocumentState:
    """What the registry already knows about a document."""

    document_id: uuid.UUID
    file_hash_sha256: str
    embedding_model: str | None
    vectors_indexed_at: datetime | None
    minio_key: str | None
    tag_name: str
    chunk_count: int


@dataclass(frozen=True, slots=True)
class ChunkRow:
    """One chunk as it is written to `document_chunks`."""

    chunk_id: uuid.UUID
    chunk_index: int
    text: str
    token_count: int
    section_heading: str | None
    source_locators: tuple[dict[str, Any], ...]
    qdrant_point_id: uuid.UUID
    tag_id: int | None = None


def connect(settings):
    """Open a connection with autocommit off, so each document is one unit."""
    import psycopg

    try:
        return psycopg.connect(
            host=settings.postgres_host,
            port=settings.postgres_port,
            dbname=settings.postgres_db,
            user=settings.postgres_user,
            password=settings.pg_password,
            autocommit=False,
        )
    except Exception as exc:  # reported with context below
        raise RegistryError(
            f"Cannot connect to PostgreSQL at {settings.postgres_host}:"
            f"{settings.postgres_port}/{settings.postgres_db}: {exc}"
        ) from exc


# ── Reference data ───────────────────────────────────────────────────────


def tag_id_for(conn, tag_name: str) -> int:
    """Look up a tag, refusing to invent one that does not exist."""
    with conn.cursor() as cur:
        cur.execute("SELECT tag_id FROM document_tags WHERE tag_name = %s", (tag_name,))
        row = cur.fetchone()
        if row:
            return int(row[0])

        cur.execute("SELECT tag_name FROM document_tags ORDER BY tag_name")
        known = ", ".join(name for (name,) in cur.fetchall()) or "(none)"

    raise RegistryError(
        f"Document tag {tag_name!r} does not exist. Known tags: {known}. Add it "
        "to db/init/004_loader_schema.sql (or grant it in document_tags) rather "
        "than letting the loader create classifications at runtime."
    )


def assert_tags_exist(conn, tag_names) -> None:
    """Check a whole tag policy against the database before a run starts.

    Reports every unknown name at once, so a mistyped rule set is fixed in one
    pass rather than one failed run at a time.
    """
    wanted = sorted(set(tag_names))
    if not wanted:
        return

    with conn.cursor() as cur:
        cur.execute(
            "SELECT tag_name FROM document_tags WHERE tag_name = ANY(%s)", (wanted,)
        )
        found = {name for (name,) in cur.fetchall()}
        missing = [name for name in wanted if name not in found]
        if not missing:
            return

        cur.execute("SELECT tag_name FROM document_tags ORDER BY tag_name")
        known = ", ".join(name for (name,) in cur.fetchall()) or "(none)"

    raise RegistryError(
        f"Unknown document tag(s): {', '.join(repr(name) for name in missing)}. "
        f"Known tags: {known}. Fix --tag, INGEST_DEFAULT_TAG, or INGEST_TAG_RULES, "
        "or add the tag to db/init/004_loader_schema.sql."
    )


def ensure_source(
    conn, *, source_type: str, source_name: str, config: dict[str, Any]
) -> int:
    """Register the data source, returning its id."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO data_sources (source_type, source_name, config)
            VALUES (%s, %s, %s)
            ON CONFLICT (source_type, source_name) DO UPDATE
                SET config = EXCLUDED.config
            RETURNING source_id
            """,
            (source_type, source_name, json.dumps(config)),
        )
        return int(cur.fetchone()[0])


# ── Job bookkeeping ──────────────────────────────────────────────────────


def start_job(conn, *, source_id: int, trigger_type: str) -> uuid.UUID:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ingestion_jobs (source_id, trigger_type, status, started_at)
            VALUES (%s, %s, 'running', NOW())
            RETURNING job_id
            """,
            (source_id, trigger_type),
        )
        return cur.fetchone()[0]


def finish_job(
    conn,
    job_id: uuid.UUID,
    *,
    status: str,
    discovered: int,
    loaded: int,
    skipped: int,
    failed: int,
    errors: Sequence[dict[str, Any]] = (),
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ingestion_jobs
               SET status = %s::ingestion_status,
                   completed_at = NOW(),
                   docs_discovered = %s,
                   docs_ingested = %s,
                   docs_skipped = %s,
                   docs_failed = %s,
                   error_log = %s
             WHERE job_id = %s
            """,
            (
                status,
                discovered,
                loaded,
                skipped,
                failed,
                json.dumps(list(errors)) if errors else None,
                job_id,
            ),
        )


# ── Documents ────────────────────────────────────────────────────────────


def document_state(conn, *, source_type: str, external_id: str) -> DocumentState | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.document_id, d.file_hash_sha256, d.embedding_model,
                   d.vectors_indexed_at, d.minio_key, t.tag_name, d.chunk_count
              FROM documents d
              JOIN document_tags t ON t.tag_id = d.tag_id
             WHERE d.source_type = %s
               AND d.external_id = %s
               AND d.is_deleted = FALSE
            """,
            (source_type, external_id),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return DocumentState(
        document_id=row[0],
        file_hash_sha256=row[1],
        embedding_model=row[2],
        vectors_indexed_at=row[3],
        minio_key=row[4],
        tag_name=row[5],
        chunk_count=row[6],
    )


def upsert_document(
    conn,
    *,
    source_type: str,
    external_id: str,
    filename: str,
    mime_type: str,
    source_uri: str,
    minio_key: str,
    tag_id: int,
    file_hash_sha256: str,
    source_id: int,
    external_modified_at: datetime | None,
    job_id: uuid.UUID | None,
    chunk_count: int,
) -> uuid.UUID:
    """Insert or update the registry row, marking its vectors as not yet built."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO documents (
                filename, mime_type, source_uri, minio_key, tag_id,
                file_hash_sha256, source_id, source_type, external_id,
                external_modified_at, ingestion_job_id, chunk_count
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (source_type, external_id) WHERE is_deleted = FALSE
            DO UPDATE SET
                filename = EXCLUDED.filename,
                mime_type = EXCLUDED.mime_type,
                source_uri = EXCLUDED.source_uri,
                minio_key = EXCLUDED.minio_key,
                file_hash_sha256 = EXCLUDED.file_hash_sha256,
                source_id = EXCLUDED.source_id,
                external_modified_at = EXCLUDED.external_modified_at,
                ingestion_job_id = EXCLUDED.ingestion_job_id,
                chunk_count = EXCLUDED.chunk_count,
                ingested_at = NOW(),
                tag_id = EXCLUDED.tag_id,
                vectors_indexed_at = NULL,
                embedding_model = NULL
            RETURNING document_id
            """,
            (
                filename,
                mime_type,
                source_uri,
                minio_key,
                tag_id,
                file_hash_sha256,
                source_id,
                source_type,
                external_id,
                external_modified_at,
                job_id,
                chunk_count,
            ),
        )
        return cur.fetchone()[0]


def replace_chunks(
    conn, document_id: uuid.UUID, chunks: Sequence[ChunkRow], *, embedding_model: str
) -> None:
    """Swap in a document's chunks wholesale.

    Deleting first is what makes a re-run of an *edited* document correct: the
    new text may produce fewer chunks, and updating in place would leave the
    tail of the previous version readable.
    """
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM document_chunks WHERE document_id = %s", (document_id,)
        )
        cur.executemany(
            """
            INSERT INTO document_chunks (
                chunk_id, document_id, chunk_index, chunk_text, char_count,
                qdrant_point_id, embedding_model, token_count, section_heading,
                source_locators, tag_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s, (
                SELECT tag_id FROM documents WHERE document_id = %s
            )))
            """,
            [
                (
                    chunk.chunk_id,
                    document_id,
                    chunk.chunk_index,
                    chunk.text,
                    len(chunk.text),
                    chunk.qdrant_point_id,
                    embedding_model,
                    chunk.token_count,
                    chunk.section_heading,
                    json.dumps(list(chunk.source_locators)),
                    chunk.tag_id,
                    document_id,
                )
                for chunk in chunks
            ],
        )
        cur.execute(
            "UPDATE documents SET chunk_count = %s WHERE document_id = %s",
            (len(chunks), document_id),
        )


def mark_vectors_indexed(conn, document_id: uuid.UUID, *, embedding_model: str) -> None:
    """Record that Qdrant now holds this document's vectors."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE documents
               SET vectors_indexed_at = NOW(), embedding_model = %s
             WHERE document_id = %s
            """,
            (embedding_model, document_id),
        )


def apply_section_rbac_schema(conn) -> None:
    """Run 005 on an already-initialized volume that never saw that file."""
    from pathlib import Path

    sql_path = Path(__file__).resolve().parents[3] / "db" / "init" / "005_section_rbac.sql"
    script = sql_path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(script)


def lookup_user_grants(
    conn, subject: str
) -> tuple[int, str, tuple[str, ...], bool] | None:
    """Return (user_id, role_name, allowed_tags, sees_all) for an OAuth subject."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT user_id, role_name, allowed_tags, sees_all
              FROM v_user_allowed_tags
             WHERE oauth_subject = %s
            """,
            (subject,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    tags = tuple(tag for tag in (row[2] or []) if tag)
    return int(row[0]), str(row[1]), tags, bool(row[3])


def insert_audit(
    conn,
    *,
    user_id: int | None,
    action: str,
    response_status: str,
    query_text: str | None = None,
    response_text: str | None = None,
    chunks_returned: tuple[str, ...] = (),
    mcp_tool_name: str | None = None,
    mcp_client_id: str | None = None,
    mcp_request_id: str | None = None,
    granted_scopes: tuple[str, ...] = (),
    allowed_tags: tuple[str, ...] = (),
) -> None:
    """Append one audit row. Never update or delete."""
    chunk_ids = None
    if chunks_returned:
        chunk_ids = [uuid.UUID(str(chunk_id)) for chunk_id in chunks_returned]
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit_logs (
                user_id, action, query_text, response_text, chunks_returned,
                response_status, mcp_tool_name, mcp_client_id, mcp_request_id,
                granted_scopes, allowed_tags
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                action,
                query_text,
                response_text,
                chunk_ids,
                response_status,
                mcp_tool_name,
                mcp_client_id,
                mcp_request_id,
                list(granted_scopes) or None,
                list(allowed_tags) or None,
            ),
        )


def authorized_chunks(
    conn,
    chunk_ids: Sequence[str],
    allowed_tags: Sequence[str],
) -> list[dict[str, Any]]:
    """Return chunk text only when the document tag is in `allowed_tags`.

    Qdrant is untrusted for authorization: ids it returns are re-checked here
    before any text leaves PostgreSQL.
    """
    if not chunk_ids or not allowed_tags:
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT dc.chunk_id, dc.chunk_text, dc.chunk_index,
                   d.document_id, d.filename, t.tag_name
              FROM document_chunks dc
              JOIN documents d ON d.document_id = dc.document_id
              JOIN document_tags t ON t.tag_id = COALESCE(dc.tag_id, d.tag_id)
             WHERE dc.chunk_id = ANY(%s)
               AND d.is_deleted = FALSE
               AND t.tag_name = ANY(%s)
            """,
            (list(chunk_ids), list(allowed_tags)),
        )
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def authorized_chunk(
    conn, chunk_id: str, allowed_tags: Sequence[str]
) -> dict[str, Any] | None:
    rows = authorized_chunks(conn, [chunk_id], allowed_tags)
    return rows[0] if rows else None


def authorized_document(
    conn, document_id: str, allowed_tags: Sequence[str]
) -> dict[str, Any] | None:
    if not allowed_tags:
        return None
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.document_id, d.filename, d.mime_type, d.source_uri,
                   d.ingested_at, d.chunk_count, t.tag_name
              FROM documents d
              JOIN document_tags t ON t.tag_id = d.tag_id
             WHERE d.document_id = %s
               AND d.is_deleted = FALSE
               AND t.tag_name = ANY(%s)
            """,
            (document_id, list(allowed_tags)),
        )
        row = cur.fetchone()
    if row is None:
        return None
    columns = [
        "document_id",
        "filename",
        "mime_type",
        "source_uri",
        "ingested_at",
        "chunk_count",
        "tag_name",
    ]
    return dict(zip(columns, row, strict=True))


def soft_delete_missing(
    conn, *, source_type: str, keep_external_ids: Sequence[str]
) -> list[str]:
    """Mark source documents not in this run as deleted. Return their UUIDs."""
    keep = list(keep_external_ids)
    with conn.cursor() as cur:
        if keep:
            cur.execute(
                """
                UPDATE documents
                   SET is_deleted = TRUE
                 WHERE source_type = %s
                   AND is_deleted = FALSE
                   AND external_id <> ALL(%s)
             RETURNING document_id
                """,
                (source_type, keep),
            )
        else:
            cur.execute(
                """
                UPDATE documents
                   SET is_deleted = TRUE
                 WHERE source_type = %s
                   AND is_deleted = FALSE
             RETURNING document_id
                """,
                (source_type,),
            )
        return [str(row[0]) for row in cur.fetchall()]

