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
    external_modified_at: datetime | None = None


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
                   d.vectors_indexed_at, d.minio_key, t.tag_name, d.chunk_count,
                   d.external_modified_at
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
        external_modified_at=row[7],
    )


def indexed_document_by_filename(
    conn,
    *,
    source_type: str,
    filename: str,
    embedding_model: str,
) -> DocumentState | None:
    """Return an already-vectorized doc with this filename, if any.

    Used to skip Drive copies of the same signed PDF under a different file id.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.document_id, d.file_hash_sha256, d.embedding_model,
                   d.vectors_indexed_at, d.minio_key, t.tag_name, d.chunk_count,
                   d.external_modified_at
              FROM documents d
              JOIN document_tags t ON t.tag_id = d.tag_id
             WHERE d.source_type = %s
               AND d.filename = %s
               AND d.embedding_model = %s
               AND d.is_deleted = FALSE
               AND d.vectors_indexed_at IS NOT NULL
               AND d.chunk_count > 0
               AND d.minio_key IS NOT NULL
             ORDER BY d.vectors_indexed_at DESC
             LIMIT 1
            """,
            (source_type, filename, embedding_model),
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
        external_modified_at=row[7],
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
    """Apply RBAC + later MCP schema files on an already-initialized volume.

    Skips when stage schema is already present so parallel ingest workers do
    not fight the live loader for AccessExclusiveLock (deadlocks).
    """
    from pathlib import Path

    init_dir = Path(__file__).resolve().parents[3] / "db" / "init"
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1
              FROM information_schema.tables
             WHERE table_schema = 'public'
               AND table_name = 'stage_chats'
            """
        )
        if cur.fetchone() is not None:
            return
        for name in (
            "005_section_rbac.sql",
            "006_conversation_audit.sql",
            "007_email_multitag.sql",
            "008_stage_feedback.sql",
            "009_stage_incidents.sql",
            "010_stage_profiles.sql",
            "011_stage_chats.sql",
            "012_section_roles_folded.sql",
        ):
            cur.execute((init_dir / name).read_text(encoding="utf-8"))


def list_placeholder_roles(conn) -> list[dict[str, object]]:
    """Placeholder users seeded as `role:<section>` for local MCP demos."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.oauth_subject,
                   r.role_name,
                   r.sees_all,
                   v.allowed_tags
              FROM users u
              JOIN roles r ON r.role_id = u.role_id
              JOIN v_user_allowed_tags v ON v.oauth_subject = u.oauth_subject
             WHERE u.is_active
               AND u.oauth_subject LIKE 'role:%'
             ORDER BY r.sees_all DESC, r.role_name
            """
        )
        rows = cur.fetchall()
    return [
        {
            "subject": str(row[0]),
            "role_name": str(row[1]),
            "sees_all": bool(row[2]),
            "allowed_tags": tuple(tag for tag in (row[3] or []) if tag),
        }
        for row in rows
    ]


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


def list_role_flags(conn) -> list[tuple[str, bool]]:
    """Every role name and whether it sees the whole corpus."""
    with conn.cursor() as cur:
        cur.execute("SELECT role_name, sees_all FROM roles ORDER BY role_name")
        return [(str(name).casefold(), bool(sees_all)) for name, sees_all in cur.fetchall()]


def ensure_stage_subject(conn, role_key: str) -> None:
    """Make `role:<key>` a real user whose grants are those sections.

    One section already has a placeholder user. Several sections need one user
    with both roles so the view unions the tags. totgresca alone is a role
    that can read only that tag. Junta already exists.
    """
    key = role_key.strip().casefold()
    if key != "totgresca" and (
        not key
        or any(
            part in {"", "totgresca", "restricted"}
            for part in key.split("+")
            if key != "totgresca"
        )
    ):
        raise ValueError(f"Rol de stage invàlid: {role_key!r}")
    with conn.cursor() as cur:
        if key == "totgresca":
            _ensure_totgresca_subject(cur)
            return
        cur.execute(
            "SELECT role_name, role_id, sees_all FROM roles WHERE lower(role_name) = ANY(%s)",
            (key.split("+"),),
        )
        rows = [(str(name).casefold(), int(role_id), bool(sees_all)) for name, role_id, sees_all in cur.fetchall()]
        if len(rows) != len(key.split("+")):
            raise ValueError(f"Rol de stage invàlid: {role_key!r}")
        if any(sees_all for _, _, sees_all in rows):
            return
        subject = f"role:{key}"
        cur.execute("SELECT user_id FROM users WHERE oauth_subject = %s", (subject,))
        existing = cur.fetchone()
        if existing is not None and len(rows) == 1:
            return
        role_ids = [role_id for _, role_id, _ in sorted(rows)]
        email = f"{key}@sections.telecogresca.local"
        cur.execute(
            """
            INSERT INTO users (email, password_hash, full_name, role_id, oauth_subject)
            VALUES (%s, '!disabled', %s, %s, %s)
            ON CONFLICT (email) DO UPDATE
                SET oauth_subject = EXCLUDED.oauth_subject,
                    role_id = EXCLUDED.role_id,
                    is_active = TRUE
            RETURNING user_id
            """,
            (email, f"Stage {key}", role_ids[0], subject),
        )
        user_id = int(cur.fetchone()[0])
        cur.execute("DELETE FROM user_roles WHERE user_id = %s", (user_id,))
        for role_id in role_ids:
            cur.execute(
                "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (user_id, role_id),
            )
            cur.execute(
                """
                INSERT INTO role_mcp_scopes (role_id, scope_name)
                VALUES (%s, 'rag:search'), (%s, 'rag:read_document')
                ON CONFLICT DO NOTHING
                """,
                (role_id, role_id),
            )


def _ensure_totgresca_subject(cur) -> None:
    cur.execute(
        """
        INSERT INTO roles (role_name, description, sees_all)
        VALUES ('totgresca', 'Shared minutes for someone in no section.', FALSE)
        ON CONFLICT (role_name) DO UPDATE SET sees_all = FALSE
        RETURNING role_id
        """
    )
    role_id = int(cur.fetchone()[0])
    cur.execute(
        """
        INSERT INTO role_permissions (role_id, tag_id)
        SELECT %s, tag_id FROM document_tags WHERE tag_name = 'totgresca'
        ON CONFLICT DO NOTHING
        """,
        (role_id,),
    )
    cur.execute(
        """
        INSERT INTO role_mcp_scopes (role_id, scope_name)
        VALUES (%s, 'rag:search'), (%s, 'rag:read_document')
        ON CONFLICT DO NOTHING
        """,
        (role_id, role_id),
    )
    cur.execute(
        """
        INSERT INTO users (email, password_hash, full_name, role_id, oauth_subject)
        VALUES ('totgresca@sections.telecogresca.local', '!disabled', 'Totgresca only', %s, 'role:totgresca')
        ON CONFLICT (email) DO UPDATE
            SET oauth_subject = EXCLUDED.oauth_subject,
                role_id = EXCLUDED.role_id,
                is_active = TRUE
        RETURNING user_id
        """,
        (role_id,),
    )
    user_id = int(cur.fetchone()[0])
    cur.execute("DELETE FROM user_roles WHERE user_id = %s", (user_id,))
    cur.execute(
        "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (user_id, role_id),
    )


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
    conversation_id: str | None = None,
    conversation_turn: int | None = None,
    tester_email: str | None = None,
) -> int:
    """Append one audit row. Never update or delete."""
    chunk_ids = None
    if chunks_returned:
        chunk_ids = [uuid.UUID(str(chunk_id)) for chunk_id in chunks_returned]
    thread = (conversation_id or "").strip() or None
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit_logs (
                user_id, action, query_text, response_text, chunks_returned,
                response_status, mcp_tool_name, mcp_client_id, mcp_request_id,
                granted_scopes, allowed_tags, conversation_id, conversation_turn,
                tester_email
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING log_id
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
                thread,
                conversation_turn,
                (tester_email or "").strip() or None,
            ),
        )
        return int(cur.fetchone()[0])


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
                   d.document_id, d.filename, d.external_modified_at,
                   COALESCE(
                       (
                           SELECT tg.tag_name
                             FROM document_tag_links l
                             JOIN document_tags tg ON tg.tag_id = l.tag_id
                            WHERE l.document_id = d.document_id
                              AND tg.tag_name = ANY(%s)
                            ORDER BY tg.tag_name
                            LIMIT 1
                       ),
                       t.tag_name
                   ) AS tag_name
              FROM document_chunks dc
              JOIN documents d ON d.document_id = dc.document_id
              JOIN document_tags t ON t.tag_id = COALESCE(dc.tag_id, d.tag_id)
             WHERE dc.chunk_id = ANY(%s)
               AND d.is_deleted = FALSE
               AND (
                    EXISTS (
                        SELECT 1
                          FROM document_tag_links l
                          JOIN document_tags tg ON tg.tag_id = l.tag_id
                         WHERE l.document_id = d.document_id
                           AND tg.tag_name = ANY(%s)
                    )
                    OR (
                        NOT EXISTS (
                            SELECT 1 FROM document_tag_links l
                             WHERE l.document_id = d.document_id
                        )
                        AND t.tag_name = ANY(%s)
                    )
               )
            """,
            (list(allowed_tags), list(chunk_ids), list(allowed_tags), list(allowed_tags)),
        )
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def authorized_chunk(
    conn, chunk_id: str, allowed_tags: Sequence[str]
) -> dict[str, Any] | None:
    rows = authorized_chunks(conn, [chunk_id], allowed_tags)
    return rows[0] if rows else None


def authorized_lexical_chunks(
    conn,
    allowed_tags: Sequence[str],
    *,
    years: Sequence[int],
    filename_needles: Sequence[str] = (),
    text_needles: Sequence[str] = (),
    limit: int = 40,
) -> list[dict[str, Any]]:
    """RBAC-checked lexical pull to rescue year/topic hits hybrid missed.

    Restricts to documents whose filename carries a preferred calendar year
    (proxy for the Drive year folder) and that also match at least one topic
    needle in the filename or chunk text.
    """
    if not allowed_tags or not years or limit <= 0:
        return []
    year_patterns = [f"%{int(year)}%" for year in years]
    file_pats = [f"%{needle}%" for needle in filename_needles if str(needle).strip()]
    text_pats = [f"%{needle}%" for needle in text_needles if str(needle).strip()]
    topic_pats = list(dict.fromkeys([*file_pats, *text_pats]))
    if not topic_pats:
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT dc.chunk_id, dc.chunk_text, dc.chunk_index,
                   d.document_id, d.filename, d.external_modified_at,
                   COALESCE(
                       (
                           SELECT tg.tag_name
                             FROM document_tag_links l
                             JOIN document_tags tg ON tg.tag_id = l.tag_id
                            WHERE l.document_id = d.document_id
                              AND tg.tag_name = ANY(%s)
                            ORDER BY tg.tag_name
                            LIMIT 1
                       ),
                       t.tag_name
                   ) AS tag_name
              FROM document_chunks dc
              JOIN documents d ON d.document_id = dc.document_id
              JOIN document_tags t ON t.tag_id = COALESCE(dc.tag_id, d.tag_id)
             WHERE d.is_deleted = FALSE
               AND (
                    EXISTS (
                        SELECT 1
                          FROM document_tag_links l
                          JOIN document_tags tg ON tg.tag_id = l.tag_id
                         WHERE l.document_id = d.document_id
                           AND tg.tag_name = ANY(%s)
                    )
                    OR (
                        NOT EXISTS (
                            SELECT 1 FROM document_tag_links l
                             WHERE l.document_id = d.document_id
                        )
                        AND t.tag_name = ANY(%s)
                    )
               )
               AND d.filename ILIKE ANY(%s)
               AND (
                    d.filename ILIKE ANY(%s)
                    OR dc.chunk_text ILIKE ANY(%s)
               )
             ORDER BY
               CASE WHEN d.filename ILIKE ANY(%s) THEN 0 ELSE 1 END,
               CASE WHEN dc.chunk_text ILIKE ANY(%s) THEN 0 ELSE 1 END,
               dc.chunk_index
             LIMIT %s
            """,
            (
                list(allowed_tags),
                list(allowed_tags),
                list(allowed_tags),
                year_patterns,
                topic_pats,
                topic_pats,
                file_pats or topic_pats,
                text_pats or topic_pats,
                int(limit),
            ),
        )
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def authorized_document(
    conn, document_id: str, allowed_tags: Sequence[str]
) -> dict[str, Any] | None:
    if not allowed_tags:
        return None
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.document_id, d.filename, d.mime_type, d.source_uri,
                   d.ingested_at, d.chunk_count,
                   COALESCE(
                       (
                           SELECT tg.tag_name
                             FROM document_tag_links l
                             JOIN document_tags tg ON tg.tag_id = l.tag_id
                            WHERE l.document_id = d.document_id
                              AND tg.tag_name = ANY(%s)
                            ORDER BY tg.tag_name
                            LIMIT 1
                       ),
                       t.tag_name
                   ) AS tag_name
              FROM documents d
              JOIN document_tags t ON t.tag_id = d.tag_id
             WHERE d.document_id = %s
               AND d.is_deleted = FALSE
               AND (
                    EXISTS (
                        SELECT 1
                          FROM document_tag_links l
                          JOIN document_tags tg ON tg.tag_id = l.tag_id
                         WHERE l.document_id = d.document_id
                           AND tg.tag_name = ANY(%s)
                    )
                    OR (
                        NOT EXISTS (
                            SELECT 1 FROM document_tag_links l
                             WHERE l.document_id = d.document_id
                        )
                        AND t.tag_name = ANY(%s)
                    )
               )
            """,
            (list(allowed_tags), document_id, list(allowed_tags), list(allowed_tags)),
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


def authorized_document_chunks(
    conn, document_id: str, allowed_tags: Sequence[str]
) -> list[dict[str, Any]]:
    """Chunk text of one document, only after the document itself is granted."""
    if authorized_document(conn, document_id, allowed_tags) is None:
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT chunk_id, chunk_index, chunk_text
              FROM document_chunks
             WHERE document_id = %s
             ORDER BY chunk_index
            """,
            (document_id,),
        )
        rows = cur.fetchall()
    return [
        {"chunk_id": str(row[0]), "chunk_index": int(row[1]), "text": row[2]}
        for row in rows
    ]


def authorized_sibling_chunks(
    conn,
    document_id: str,
    allowed_tags: Sequence[str],
    *,
    sheet_hint: str = "",
    limit: int = 40,
) -> list[dict[str, Any]]:
    """RBAC-checked chunks of one document, optionally biased to one sheet.

    Used after hybrid+rerank to complete a spreadsheet list (e.g. every row
    of «Opcions cartell») without trusting Qdrant for authorization.
    """
    if not document_id or not allowed_tags or limit <= 0:
        return []
    if authorized_document(conn, document_id, allowed_tags) is None:
        return []
    sheet = (sheet_hint or "").strip()
    with conn.cursor() as cur:
        if sheet:
            cur.execute(
                """
                SELECT dc.chunk_id, dc.chunk_text, dc.chunk_index,
                       d.document_id, d.filename, d.external_modified_at,
                       COALESCE(
                           (
                               SELECT tg.tag_name
                                 FROM document_tag_links l
                                 JOIN document_tags tg ON tg.tag_id = l.tag_id
                                WHERE l.document_id = d.document_id
                                  AND tg.tag_name = ANY(%s)
                                ORDER BY tg.tag_name
                                LIMIT 1
                           ),
                           t.tag_name
                       ) AS tag_name
                  FROM document_chunks dc
                  JOIN documents d ON d.document_id = dc.document_id
                  JOIN document_tags t ON t.tag_id = COALESCE(dc.tag_id, d.tag_id)
                 WHERE d.document_id = %s
                   AND d.is_deleted = FALSE
                   AND (
                        dc.chunk_text ILIKE %s
                        OR dc.chunk_text ILIKE %s
                   )
                 ORDER BY dc.chunk_index
                 LIMIT %s
                """,
                (
                    list(allowed_tags),
                    document_id,
                    f"%SHEET: {sheet}%",
                    f"%Pestanya: {sheet}%",
                    int(limit),
                ),
            )
        else:
            cur.execute(
                """
                SELECT dc.chunk_id, dc.chunk_text, dc.chunk_index,
                       d.document_id, d.filename, d.external_modified_at,
                       COALESCE(
                           (
                               SELECT tg.tag_name
                                 FROM document_tag_links l
                                 JOIN document_tags tg ON tg.tag_id = l.tag_id
                                WHERE l.document_id = d.document_id
                                  AND tg.tag_name = ANY(%s)
                                ORDER BY tg.tag_name
                                LIMIT 1
                           ),
                           t.tag_name
                       ) AS tag_name
                  FROM document_chunks dc
                  JOIN documents d ON d.document_id = dc.document_id
                  JOIN document_tags t ON t.tag_id = COALESCE(dc.tag_id, d.tag_id)
                 WHERE d.document_id = %s
                   AND d.is_deleted = FALSE
                 ORDER BY dc.chunk_index
                 LIMIT %s
                """,
                (list(allowed_tags), document_id, int(limit)),
            )
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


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


def set_document_tags(conn, document_id, tag_names: Sequence[str]) -> None:
    """Replace the link set. Used for a mail document, whose tags are the headers."""
    tag_ids = [tag_id_for(conn, name) for name in tag_names]
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM document_tag_links WHERE document_id = %s", (document_id,)
        )
        for tag_id in tag_ids:
            cur.execute(
                "INSERT INTO document_tag_links (document_id, tag_id) VALUES (%s, %s)",
                (document_id, tag_id),
            )


def add_document_tags(conn, document_id, tag_names: Sequence[str]) -> list[str]:
    """Union tags onto a document, keeping the tag it was ingested with.

    The first link row copies `documents.tag_id`, so a Drive file that had no
    links does not lose its original section when a mail attachment widens it.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO document_tag_links (document_id, tag_id)
            SELECT document_id, tag_id FROM documents WHERE document_id = %s
            ON CONFLICT DO NOTHING
            """,
            (document_id,),
        )
        for name in tag_names:
            cur.execute(
                """
                INSERT INTO document_tag_links (document_id, tag_id)
                SELECT %s, tag_id FROM document_tags WHERE tag_name = %s
                ON CONFLICT DO NOTHING
                """,
                (document_id, name),
            )
        cur.execute(
            """
            SELECT t.tag_name
              FROM document_tag_links l
              JOIN document_tags t ON t.tag_id = l.tag_id
             WHERE l.document_id = %s
             ORDER BY t.tag_name
            """,
            (document_id,),
        )
        return [row[0] for row in cur.fetchall()]


def find_document_id(
    conn, *, sha256: str = "", fingerprint: str = ""
) -> str | None:
    """An existing document with the same bytes, or the same extracted text."""
    with conn.cursor() as cur:
        if sha256:
            cur.execute(
                """
                SELECT document_id FROM documents
                 WHERE file_hash_sha256 = %s AND is_deleted = FALSE
                 LIMIT 1
                """,
                (sha256,),
            )
            row = cur.fetchone()
            if row:
                return str(row[0])
        if fingerprint:
            cur.execute(
                """
                SELECT document_id FROM documents
                 WHERE text_fingerprint = %s AND is_deleted = FALSE
                 LIMIT 1
                """,
                (fingerprint,),
            )
            row = cur.fetchone()
            if row:
                return str(row[0])
    return None


def link_email_attachment(
    conn, message_document_id, attachment_document_id, filename: str
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO email_document_links (
                message_document_id, attachment_document_id, filename
            )
            VALUES (%s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (message_document_id, attachment_document_id, filename),
        )


def upsert_email_metadata(conn, **fields) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO email_metadata (
                document_id, message_id, thread_id, subject, sender_email,
                sender_name, recipients, in_reply_to, sent_at, has_attachments,
                labels
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (document_id) DO UPDATE SET
                message_id = EXCLUDED.message_id,
                thread_id = EXCLUDED.thread_id,
                subject = EXCLUDED.subject,
                sender_email = EXCLUDED.sender_email,
                sender_name = EXCLUDED.sender_name,
                recipients = EXCLUDED.recipients,
                in_reply_to = EXCLUDED.in_reply_to,
                sent_at = EXCLUDED.sent_at,
                has_attachments = EXCLUDED.has_attachments,
                labels = EXCLUDED.labels
            """,
            (
                fields["document_id"],
                fields["message_id"],
                fields["thread_id"],
                fields["subject"],
                fields["sender_email"],
                fields["sender_name"],
                fields["recipients"],
                fields["in_reply_to"] or None,
                fields["sent_at"],
                fields["has_attachments"],
                list(fields["labels"]) or None,
            ),
        )


def upsert_person(
    conn, *, email: str, display_name: str, role_title: str, seen_at
) -> None:
    if not email:
        return
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO people (email, display_name, role_title, first_seen, last_seen)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (email, role_title) DO UPDATE SET
                display_name = COALESCE(EXCLUDED.display_name, people.display_name),
                first_seen = LEAST(people.first_seen, EXCLUDED.first_seen),
                last_seen = GREATEST(people.last_seen, EXCLUDED.last_seen)
            """,
            (email, display_name or None, role_title or "", seen_at, seen_at),
        )


def set_text_fingerprint(conn, document_id, fingerprint: str) -> None:
    if not fingerprint:
        return
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE documents SET text_fingerprint = %s WHERE document_id = %s",
            (fingerprint, document_id),
        )


def read_sync_cursor(conn, source_id: int) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT sync_cursor FROM data_sources WHERE source_id = %s", (source_id,)
        )
        row = cur.fetchone()
    return str(row[0] or "") if row else ""


def write_sync_cursor(conn, source_id: int, cursor: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE data_sources SET sync_cursor = %s, last_sync_at = NOW() WHERE source_id = %s",
            (cursor, source_id),
        )


def authorized_thread_chunks(
    conn,
    document_ids: Sequence[str],
    allowed_tags: Sequence[str],
    exclude_chunk_ids: Sequence[str],
    limit: int,
) -> list[dict[str, Any]]:
    """Other messages of the same thread, re-checked against `allowed_tags`.

    Only the first chunk of each neighbour is returned. A message the role
    cannot read is absent, even when it sits in the same thread.
    """
    if not document_ids or not allowed_tags or limit <= 0:
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT dc.chunk_id, dc.chunk_text, dc.chunk_index,
                   d.document_id, d.filename, d.external_modified_at, t.tag_name
              FROM email_metadata mine
              JOIN email_metadata em ON em.thread_id = mine.thread_id
              JOIN documents d ON d.document_id = em.document_id
              JOIN document_chunks dc
                ON dc.document_id = d.document_id AND dc.chunk_index = 0
              JOIN document_tags t ON t.tag_id = COALESCE(dc.tag_id, d.tag_id)
             WHERE mine.document_id = ANY(%s)
               AND em.thread_id IS NOT NULL
               AND d.is_deleted = FALSE
               AND NOT (dc.chunk_id = ANY(%s))
               AND (
                    EXISTS (
                        SELECT 1
                          FROM document_tag_links l
                          JOIN document_tags tg ON tg.tag_id = l.tag_id
                         WHERE l.document_id = d.document_id
                           AND tg.tag_name = ANY(%s)
                    )
                    OR (
                        NOT EXISTS (
                            SELECT 1 FROM document_tag_links l
                             WHERE l.document_id = d.document_id
                        )
                        AND t.tag_name = ANY(%s)
                    )
               )
             ORDER BY em.sent_at
             LIMIT %s
            """,
            (
                list(document_ids),
                list(exclude_chunk_ids) or ["00000000-0000-0000-0000-000000000000"],
                list(allowed_tags),
                list(allowed_tags),
                limit,
            ),
        )
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


